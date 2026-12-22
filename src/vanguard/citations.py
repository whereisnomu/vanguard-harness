"""Verify code locations against immutable Git blobs without executing project code."""

import hashlib
import re
import subprocess
from pathlib import Path

from .contracts import safe_relative

MAX_BLOB = 2 * 1024 * 1024


def _git(repo, *args):
    result = subprocess.run(["git", "--literal-pathspecs", *args], cwd=repo, capture_output=True,
                            timeout=30, check=False)
    if result.returncode:
        raise ValueError("Git could not resolve the requested revision or path")
    return result.stdout


def verify_citations(repo, revision, citations, claims=None):
    """Check line ranges and optional SHA-256 of exact Git blob lines."""
    repo = Path(repo).resolve()
    root = Path(_git(repo, "rev-parse", "--show-toplevel").decode().strip()).resolve()
    if repo != root:
        raise ValueError("Repository path must be the Git root")
    if not isinstance(revision, str) or not re.fullmatch(r"HEAD|[0-9a-fA-F]{7,64}", revision):
        raise ValueError("Revision must be HEAD or a commit hash")
    if not isinstance(citations, list) or len(citations) > 200 or (not citations and claims is None):
        raise ValueError("Expected up to 200 citations, with claims required for an empty list")
    commit = _git(repo, "rev-parse", "--verify", revision + "^{commit}").decode().strip()
    rows = []
    seen = set()
    for citation in citations:
        if not isinstance(citation, dict):
            raise ValueError("Each citation must be an object")
        cid = citation.get("id")
        if not isinstance(cid, str) or not 1 <= len(cid) <= 100 or cid in seen:
            raise ValueError("Citation IDs must be unique nonempty strings")
        seen.add(cid)
        row = {"id": cid, "status": "invalid"}
        try:
            path = safe_relative(citation.get("path"))
            start, end = citation.get("start_line"), citation.get("end_line")
            if type(start) is not int or type(end) is not int or not 1 <= start <= end:
                raise ValueError("Invalid line range")
            expected = citation.get("sha256")
            if expected is not None and (not isinstance(expected, str) or not re.fullmatch(r"[a-f0-9]{64}", expected)):
                raise ValueError("Invalid SHA-256")
            entry = _git(repo, "ls-tree", "-z", commit, "--", path)
            if not entry or b"\0" in entry[:-1]:
                raise ValueError("Path is missing or ambiguous")
            header, name = entry.rstrip(b"\0").split(b"\t", 1)
            mode, kind, oid = header.split()
            if name.decode("utf-8") != path or mode not in (b"100644", b"100755") or kind != b"blob":
                raise ValueError("Path must identify a regular tracked file")
            oid = oid.decode("ascii")
            if int(_git(repo, "cat-file", "-s", oid)) > MAX_BLOB:
                raise ValueError("File exceeds citation size limit")
            data = _git(repo, "cat-file", "blob", oid)
            if b"\0" in data:
                raise ValueError("Binary files cannot be cited")
            parts = data.split(b"\n")
            lines = [part + b"\n" for part in parts[:-1]]
            if parts[-1]:
                lines.append(parts[-1])
            if end > len(lines):
                raise ValueError("Line range exceeds file")
            digest = hashlib.sha256(b"".join(lines[start - 1:end])).hexdigest()
            if expected is not None and digest != expected:
                raise ValueError("Line content hash differs")
            row.update(status="verified" if expected else "located", path=path,
                       start_line=start, end_line=end, sha256=digest)
        except (ValueError, UnicodeError) as error:
            row["reason"] = str(error)
        rows.append(row)
    claim_rows = []
    if claims is not None:
        if not isinstance(claims, list) or not 1 <= len(claims) <= 200:
            raise ValueError("Expected 1..200 claim objects")
        valid = {row["id"] for row in rows if row["status"] != "invalid"}
        claim_ids = set()
        for claim in claims:
            if not isinstance(claim, dict):
                raise ValueError("Each claim must be an object")
            cid, refs = claim.get("id"), claim.get("citation_ids")
            if not isinstance(cid, str) or not 1 <= len(cid) <= 100 or cid in claim_ids:
                raise ValueError("Claim IDs must be unique nonempty strings")
            claim_ids.add(cid)
            linked = (isinstance(refs, list) and bool(refs)
                      and all(isinstance(ref, str) and ref in valid for ref in refs))
            claim_rows.append({"id": cid, "status": "linked" if linked else "unsupported"})
    return {"revision": commit,
            "ok": all(row["status"] != "invalid" for row in rows)
                  and all(row["status"] == "linked" for row in claim_rows),
            "citations": rows, "claims": claim_rows,
            "scope": "Location and optional content hash only; claim meaning requires review."}
