"""Local review notes bound to the exact recorded dispatch step."""

import hashlib
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

from .dispatch_evidence import read_dispatch_rows
from .redact import redact, secrets_from_environ
from .storage import save_json


def _steps(root):
    state = json.loads((root / "state.json").read_text(encoding="utf-8"))
    path = root / "dispatch.jsonl"
    if not path.is_file():
        raise ValueError("Run has no dispatch journal")
    grouped = {}
    for row in read_dispatch_rows(path, state):
        grouped.setdefault(row["correlation_id"], []).append(row)
    return {key: hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()
            for key, rows in grouped.items()
            if rows[0]["decision"] != "allow" or len(rows) == 2}


def add_review(directory, step, comment, author):
    root = Path(directory).resolve()
    fingerprint = _steps(root).get(step)
    if not fingerprint:
        raise ValueError("Review requires an existing completed or denied step")
    if not isinstance(comment, str) or not 1 <= len(comment.strip()) <= 2000:
        raise ValueError("Comment must contain 1..2000 characters")
    if not isinstance(author, str) or not 1 <= len(author.strip()) <= 80:
        raise ValueError("Author must contain 1..80 characters")
    secrets = secrets_from_environ()
    record = {"id": uuid.uuid4().hex, "step": step, "step_sha256": fingerprint,
              "comment": redact(comment.strip(), secrets), "author": redact(author.strip(), secrets),
              "created_at": datetime.now(timezone.utc).isoformat()}
    folder = root / "step-reviews"
    if folder.is_symlink():
        raise ValueError("Review directory must not be a symlink")
    folder.mkdir(exist_ok=True)
    save_json(folder / (record["id"] + ".json"), record)
    return record


def list_reviews(directory):
    root = Path(directory).resolve()
    steps = _steps(root)
    folder = root / "step-reviews"
    if folder.is_symlink():
        raise ValueError("Review directory must not be a symlink")
    reviews = []
    for path in sorted(folder.glob("*.json")):
        if path.is_symlink():
            raise ValueError("Review file must not be a symlink")
        record = json.loads(path.read_text(encoding="utf-8"))
        reviews.append({**record, "current": steps.get(record.get("step")) == record.get("step_sha256")})
    return sorted(reviews, key=lambda row: row["created_at"])


def export_reviews(directory, output):
    """Write a read-only review snapshot for deliberate local sharing."""
    from .traces import trace_report

    report = trace_report(directory)
    reviews = [{key: (redact(row[key], secrets_from_environ()) if key in ("comment", "author") else row[key])
                for key in ("id", "step", "step_sha256", "comment", "author", "created_at", "current")}
               for row in list_reviews(directory)]
    payload = {"version": 1, "steps": report["steps"], "reviews": reviews,
               "read_only": True}
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()
    bundle = {"payload": payload, "sha256": hashlib.sha256(encoded).hexdigest()}
    raw = json.dumps(bundle, ensure_ascii=False, indent=2).encode()
    if len(raw) > 1_048_576:
        raise ValueError("Review snapshot exceeds 1 MiB")
    with Path(output).open("xb") as stream:
        stream.write(raw)
    return {"path": str(Path(output).resolve()), "sha256": bundle["sha256"],
            "warning": "Review comments before sharing. Redaction is best-effort."}


def inspect_reviews(path):
    with Path(path).open("rb") as stream:
        raw = stream.read(1_048_577)
    if len(raw) > 1_048_576:
        raise ValueError("Review snapshot exceeds 1 MiB")
    bundle = json.loads(raw.decode("utf-8"))
    if not isinstance(bundle, dict) or set(bundle) != {"payload", "sha256"}:
        raise ValueError("Invalid review snapshot")
    payload = bundle["payload"]
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()
    if (not isinstance(payload, dict) or payload.get("version") != 1 or payload.get("read_only") is not True
            or bundle["sha256"] != hashlib.sha256(encoded).hexdigest()):
        raise ValueError("Invalid review snapshot or checksum mismatch")
    return payload
