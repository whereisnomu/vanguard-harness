"""Local, payload-free OTLP JSON and cost summaries from validated dispatch evidence."""

import hashlib
import json
import re
from decimal import Decimal
from pathlib import Path

from .dispatch_evidence import read_dispatch_rows

_LABEL = re.compile(r"[a-z][a-z0-9_]{0,47}\Z")


def _id(value, length):
    return hashlib.sha256(value.encode()).hexdigest()[:length]


def _label(value):
    return value if isinstance(value, str) and _LABEL.fullmatch(value) else "other"


def _attribute(key, value):
    if type(value) is int:
        encoded = {"intValue": str(value)}
    elif type(value) is float:
        encoded = {"doubleValue": value}
    else:
        encoded = {"stringValue": str(value)}
    return {"key": key, "value": encoded}


def trace_report(directory):
    root = Path(directory).resolve()
    state = json.loads((root / "state.json").read_text(encoding="utf-8"))
    path = root / "dispatch.jsonl"
    if not path.is_file():
        raise ValueError("Run has no dispatch journal; enable the control plane for new runs")
    rows = read_dispatch_rows(path, state)
    pending = {}
    steps = []
    spans = []
    untimed = 0
    trace_id = _id("run:" + state["run_id"], 32)
    for row in rows:
        correlation = row["correlation_id"]
        if row["kind"] == "decision":
            pending[correlation] = row
            continue
        decision = pending.pop(correlation)
        operation = _label(decision.get("operation"))
        tool = _label(decision["tool"]) if decision.get("tool") else None
        usage = row.get("usage", {})
        outcome = row.get("outcome") if row.get("outcome") in ("returned", "error") else "unknown"
        tokens = usage.get("total_tokens")
        if tokens is None and all(k in usage for k in ("prompt_tokens", "completion_tokens")):
            tokens = usage["prompt_tokens"] + usage["completion_tokens"]
        step = {"correlation_id": correlation, "task": decision["task_id"],
                "attempt": decision["attempt"], "operation": operation,
                "tool": tool, "outcome": outcome, "known_usd": row.get("cost_usd"),
                "total_tokens": tokens, "billable": decision["billable"]}
        steps.append(step)
        start, end = decision.get("time_unix_nano"), row.get("time_unix_nano")
        if type(start) is not int or type(end) is not int or not 0 < start <= end:
            untimed += 1
            continue
        attributes = [_attribute("vanguard.task", _id(step["task"], 16)),
                      _attribute("vanguard.attempt", step["attempt"]),
                      _attribute("vanguard.decision", decision["decision"])]
        for key in ("tool", "total_tokens", "known_usd"):
            if step[key] is not None:
                attributes.append(_attribute("vanguard." + key, step[key]))
        spans.append({"traceId": trace_id, "spanId": _id(correlation, 16), "name": operation,
                      "kind": 1, "startTimeUnixNano": str(start), "endTimeUnixNano": str(end),
                      "attributes": attributes, "status": {"code": 2 if outcome == "error" else 1}})
    # Denied calls and unfinished calls remain visible without inventing a duration.
    for decision in pending.values():
        untimed += 1
        steps.append({"correlation_id": decision["correlation_id"], "task": decision["task_id"], "attempt": decision["attempt"],
                      "operation": _label(decision.get("operation")), "tool": None,
                      "outcome": decision["decision"] if decision["decision"] != "allow" else "unknown",
                      "known_usd": None, "total_tokens": None, "billable": decision["billable"]})
    known = [s["known_usd"] for s in steps if s["known_usd"] is not None]
    return {"steps": steps, "known_usd": float(sum(Decimal(str(x)) for x in known)) if known else None,
            "unknown_billable_steps": sum(s["billable"] and s["known_usd"] is None for s in steps),
            "untimed_steps": untimed, "otlp": {"resourceSpans": [{
                "resource": {"attributes": [_attribute("service.name", "vanguard")]},
                "scopeSpans": [{"scope": {"name": "vanguard.dispatch"}, "spans": spans}]}]}}
