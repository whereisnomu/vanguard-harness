"""Validate version 1 local ink exports without executing any input."""

import json
import math

MAX_JSON_CHARS = 32_000_000
MAX_POINTS = 1_000_000
MAX_STROKES = 100_000


def _number(value):
    try:
        return type(value) in (int, float) and math.isfinite(value)
    except OverflowError:
        return False


def import_trajectory(json_text):
    """Return ordered strokes with normalized nullable pressure, or raise ValueError."""
    if not isinstance(json_text, str) or len(json_text) > MAX_JSON_CHARS:
        raise ValueError("Expected bounded JSON text")
    try:
        session = json.loads(json_text)
    except (ValueError, RecursionError) as error:
        raise ValueError("Invalid trajectory JSON") from error
    if not isinstance(session, dict) or type(session.get("version")) is not int or session["version"] != 1:
        raise ValueError("Unsupported trajectory version")
    width, height = session.get("width"), session.get("height")
    if not all(_number(v) and 0 < v <= 100_000 for v in (width, height)):
        raise ValueError("Invalid canvas dimensions")
    strokes = session.get("strokes")
    if not isinstance(strokes, list) or not 0 < len(strokes) <= MAX_STROKES:
        raise ValueError("Invalid strokes")
    result, previous, count = [], 0, 0
    for stroke in strokes:
        if not isinstance(stroke, list) or not stroke:
            raise ValueError("Empty or invalid stroke")
        count += len(stroke)
        if count > MAX_POINTS:
            raise ValueError("Too many points")
        points = []
        for point in stroke:
            if not isinstance(point, dict):
                raise ValueError("Invalid point")
            x, y, time, pressure = (point.get(k) for k in ("x", "y", "t_ms", "pressure"))
            if not (_number(x) and 0 <= x <= width and _number(y) and 0 <= y <= height):
                raise ValueError("Invalid coordinates")
            if not (_number(time) and time >= previous):
                raise ValueError("Invalid timestamp")
            if not result and not points and time != 0:
                raise ValueError("First timestamp must be zero")
            if pressure is not None and not (_number(pressure) and 0 <= pressure <= 1):
                raise ValueError("Invalid pressure")
            points.append({"x": x, "y": y, "t_ms": time, "pressure": pressure})
            previous = time
        result.append(points)
    return result
