"""Explicit, local promotion of reviewed dispatch comments into project memory."""

import hashlib
import json
import re
from pathlib import Path

from .memory import Memory
from .redact import redact, secrets_from_environ
from .step_review import list_reviews


def preview_feedback(repo, run_dir, review_id):
    if not isinstance(review_id, str) or not re.fullmatch(r"[a-f0-9]{32}", review_id):
        raise ValueError("Invalid review ID")
    project = Path(repo).resolve()
    run = Path(run_dir).resolve()
    state = json.loads((run / "state.json").read_text(encoding="utf-8"))
    if not isinstance(state.get("repo"), str) or Path(state["repo"]).resolve() != project:
        raise ValueError("Review does not belong to this project")
    matches = [row for row in list_reviews(run) if row.get("id") == review_id]
    if len(matches) != 1 or not matches[0].get("current"):
        raise ValueError("Review is missing or its dispatch step has changed")
    row = matches[0]
    comment = row.get("comment")
    if not isinstance(comment, str) or not 1 <= len(comment.strip()) <= 2000:
        raise ValueError("Invalid review comment")
    payload = {"project": str(project), "run_id": state["run_id"], "review_id": review_id,
               "step": row["step"], "step_sha256": row["step_sha256"],
               "comment": redact(comment.strip(), secrets_from_environ())}
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()
    return {**payload, "sha256": hashlib.sha256(encoded).hexdigest()}


def promote_feedback(repo, run_dir, review_id, expected_sha256, memory_path):
    preview = preview_feedback(repo, run_dir, review_id)
    if preview["sha256"] != expected_sha256:
        raise ValueError("Review preview digest changed; inspect it again")
    evidence = (f"run:{preview['run_id']}/step:{preview['step']}/review:{review_id}"
                f"@{preview['sha256']}")
    # The default SQLite backend is local. No export or synchronization is requested.
    memory = Memory(memory_path)
    memory.put("review:" + preview["sha256"], preview["project"], preview["comment"],
               evidence, kind="review-feedback")
    return {"stored": True, "evidence": evidence, "sha256": preview["sha256"]}
