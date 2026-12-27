"""Handle a client prompt event over stdio without sending its contents to a model."""

import argparse
import json
import re
import sys
from pathlib import Path

from .goals import GoalStore
from .requirements_formalizer import formalize

MAX_EVENT = 1024 * 1024
_REFERENCE = re.compile(r"^(?:status|resume|статус|продолжи)\s+goal:([0-9a-f]{12})\s*$", re.I)


def handle_event(event, client, repo, store):
    if not isinstance(event, dict):
        raise ValueError("Expected a client event object")
    root = Path(repo).resolve()
    cwd = event.get("cwd")
    if not isinstance(cwd, str) or not Path(cwd).is_absolute():
        raise ValueError("Expected an absolute working directory")
    if not Path(cwd).resolve().is_relative_to(root):
        return {}
    if client == "codex" and event.get("hook_event_name") != "UserPromptSubmit":
        return {}
    prompt = event.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > MAX_EVENT:
        raise ValueError("Expected a bounded non-empty prompt")
    reference = _REFERENCE.fullmatch(prompt.strip())
    if reference:
        goal = store.get(reference[1].lower(), root)
        instruction = f"Read saved Vanguard goal_id {goal['id']} and use its saved intake or run for status/resume."
    else:
        objective = formalize(prompt)["objective"]
        session, turn = event.get("session_id"), event.get("turn_id")
        for value in (session, turn):
            if value is not None and (not isinstance(value, str) or len(value) > 256):
                raise ValueError("Invalid client event identity")
        goal = store.for_event(root, objective, client, session, turn)
        instruction = (f"Vanguard goal_id {goal['id']} is saved. Formalize the request before routing. "
                       "For durable work pass this goal_id and the original request to "
                       "vanguard_prepare_task, vanguard_build_prepare or vanguard_research_init. "
                       "For status/resume use the saved intake_id or task_id. "
                       "Keep the goal active until its acceptance checks pass. For work without a "
                       "controller run, report the result and evidence with vanguard_goal_report.")
    if client == "codex":
        return {"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": instruction}}
    return {"goal_id": goal["id"], "instruction": instruction}


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--client", choices=("codex", "opencode", "pi"), required=True)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--store", required=True)
    args = parser.parse_args(argv)
    try:
        raw = sys.stdin.buffer.read(MAX_EVENT + 1)
        if len(raw) > MAX_EVENT:
            raise ValueError("Client event exceeds size limit")
        event = json.loads(raw.decode("utf-8"))
        result = handle_event(event, args.client, args.repo, GoalStore(args.store))
    except (OSError, ValueError, UnicodeError, TypeError):
        # Never echo prompt contents or secrets into the client or logs.
        warning = "Vanguard could not save the goal. Use vanguard_goal_start before routing."
        result = ({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": warning}}
                  if args.client == "codex" else {"error": warning})
    print(json.dumps(result, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
