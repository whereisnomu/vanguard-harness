"""Report bounded model and environment provenance without prompts or credentials."""

import hashlib
import json
import platform
import sys
from pathlib import Path

from . import __version__
from .client_identity import _identifier


def capture_environment():
    return {"vanguard": __version__, "python": platform.python_version(),
            "implementation": sys.implementation.name, "platform": sys.platform,
            "machine": _identifier(platform.machine()) or "unknown"}


def model_metadata(value):
    if not isinstance(value, dict):
        return {}
    result = {key: clean for key in ("model", "system_fingerprint")
              if (clean := _identifier(value.get(key))) is not None}
    seed = value.get("requested_seed")
    if type(seed) is int and 0 <= seed <= 2**32 - 1:
        result["requested_seed"] = seed
    return result


def _selection(value):
    if not isinstance(value, dict):
        return None
    result = {key: clean for key in ("backend", "provider", "model", "version")
              if (clean := _identifier(value.get(key))) is not None}
    seed = value.get("seed")
    if type(seed) is int and 0 <= seed <= 2**32 - 1:
        result["seed"] = seed
    return result


def provenance_report(directory):
    from .dispatch_evidence import read_dispatch_rows

    root = Path(directory).resolve()
    state = json.loads((root / "state.json").read_text(encoding="utf-8"))
    plan = json.loads((root / "plan.json").read_text(encoding="utf-8"))
    fingerprint = hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest()
    if state.get("plan_hash") != fingerprint:
        raise ValueError("Saved plan fingerprint does not match run state")
    runtime_path = root / "runtime.json"
    runtime = json.loads(runtime_path.read_text(encoding="utf-8")) if runtime_path.is_file() else {}
    configured = {"selected": _selection(runtime.get("selected")), "routes": {}}
    routes = runtime.get("routes", {})
    if isinstance(routes, dict):
        configured["routes"] = {role: _selection(routes[role])
                                for role in ("implementer", "researcher", "reviewer") if role in routes}
    journal = root / "dispatch.jsonl"
    if state.get("dispatch_journal_version") and not journal.is_file():
        raise ValueError("Saved dispatch journal is missing")
    rows = read_dispatch_rows(journal, state)
    reported = []
    for row in rows:
        if row["kind"] == "result":
            metadata = model_metadata(row.get("model_metadata"))
            if metadata:
                correlation = _identifier(row["correlation_id"])
                if correlation:
                    reported.append({"correlation_id": correlation, **metadata})
    environment = state.get("environment")
    if isinstance(environment, dict):
        environment = {key: clean for key in ("vanguard", "python", "implementation", "platform", "machine")
                       if (clean := _identifier(environment.get(key))) is not None}
    else:
        environment = None
    return {"schema_version": 1, "run_id": _identifier(state.get("run_id")), "plan_hash": fingerprint,
            "base": _identifier(state.get("base")), "environment": environment, "configured": configured,
            "reported": reported[-200:], "omitted_reported": max(0, len(reported) - 200),
            "note": "Requested settings and provider reports do not guarantee deterministic output."}
