"""Outcome and timing summary derived from persisted controller observations."""

import time


def build_scorecard(state, events_by_task, *, now=None, usage=None):
    tasks = state.get("tasks", {})
    attempts = sum(max(0, int(record.get("attempt", 0))) for record in tasks.values())
    phases = {}
    for event_lists in events_by_task.values():
        for events in event_lists if event_lists and isinstance(event_lists[0], list) else [event_lists]:
            for event in events:
                phase, seconds = event.get("phase"), event.get("seconds")
                if (isinstance(phase, str) and type(seconds) in (int, float)
                        and seconds >= 0):
                    phases[phase] = round(phases.get(phase, 0.0) + seconds, 3)
    usage = usage or {}
    started = state.get("started_at")
    wall = round(max(0.0, (time.time() if now is None else now) - started), 3) if type(started) in (int, float) else None
    return {
        "accepted": sum(record.get("status") == "merged" for record in tasks.values()),
        "attempted": attempts,
        "retries": max(0, attempts - len(tasks)),
        "wall_seconds": wall,
        "phase_seconds": phases,
        "usage": {
            "prompt_tokens": usage.get("prompt_tokens"),
            "completion_tokens": usage.get("completion_tokens"),
            "total_tokens": usage.get("total_tokens"),
            "cost_usd": usage.get("cost_usd"),
            "coverage": usage.get("coverage", "unknown"),
        },
        "human_correction_minutes": state.get("human_correction_minutes"),
    }
