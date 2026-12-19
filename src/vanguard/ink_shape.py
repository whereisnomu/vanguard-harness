"""Local, deterministic editing of the curvature of filled handwriting outlines.

Roundness changes curve handles and the treatment of corners. It leaves the
advance and coordinate system unchanged, including the baseline.
"""

import math
from functools import lru_cache


def _mix(a, b, t):
    return tuple(x+(y-x)*t for x, y in zip(a, b, strict=True))


def _split(curve, t):
    a, b, c = (_mix(curve[i], curve[i+1], t) for i in range(3))
    d, e = _mix(a, b, t), _mix(b, c, t)
    f = _mix(d, e, t)
    return (curve[0], a, d, f), (f, e, c, curve[3])


def _portion(curve, start, end):
    if end < 1:
        curve = _split(curve, end)[0]
    return _split(curve, start/end)[1] if start else curve


@lru_cache(maxsize=16384)
def shape_outline(path, roundness, square_corners=True):
    """Adjust curvature on a 0..1 scale without scaling the glyph.

    Small corners are rounded by trimming adjacent curves and inserting a
    quadratic join. Open contours retain their endpoints.
    """
    if not math.isfinite(roundness) or not 0 <= roundness <= 1:
        raise ValueError("roundness must be between 0 and 1")
    from fontTools.pens.basePen import BasePen
    from fontTools.pens.svgPathPen import SVGPathPen
    from fontTools.svgLib.path import parse_path

    class Contours(BasePen):
        def __init__(self):
            super().__init__(None)
            self.items, self.segments = [], []
            self.start = self.current = None

        def _moveTo(self, p):
            self.start = self.current = p

        def _lineTo(self, p):
            self.segments.append((self.current, _mix(self.current, p, 1/3),
                                  _mix(self.current, p, 2/3), p))
            self.current = p

        def _qCurveToOne(self, q, p):
            self.segments.append((self.current, _mix(self.current, q, 2/3), _mix(p, q, 2/3), p))
            self.current = p

        def _curveToOne(self, a, b, p):
            self.segments.append((self.current, a, b, p))
            self.current = p

        def finish(self, closed):
            if closed and self.current != self.start:
                self._lineTo(self.start)
            if self.segments:
                self.items.append((self.segments, closed))
            self.segments = []

        def _closePath(self):
            self.finish(True)

        def _endPath(self):
            self.finish(False)

    source = Contours()
    parse_path(path, source)
    out = SVGPathPen(None, ntos=lambda n: f"{n:.3f}".rstrip("0").rstrip(".") or "0")
    for original, closed in source.items:
        curves = []
        for a, b, c, d in original:
            # Low roundness straightens handles while retaining the endpoints.
            straight = .85*(1-roundness)
            curves.append((a, _mix(b, _mix(a, d, 1/3), straight),
                           _mix(c, _mix(a, d, 2/3), straight), d))
        trims = [0.0]*len(curves)
        if closed and len(curves) > 1:
            for i, current in enumerate(curves):
                following = curves[(i+1) % len(curves)]
                p = current[3]
                u = (p[0]-current[2][0], p[1]-current[2][1])
                v = (following[1][0]-p[0], following[1][1]-p[1])
                norm = math.hypot(*u)*math.hypot(*v)
                if norm < 1e-8:
                    continue
                cosine = max(-1, min(1, (u[0]*v[0]+u[1]*v[1])/norm))
                length = min(math.dist(current[0], p), math.dist(p, following[3]))
                if length > 1e-6:
                    trims[i] = min(.38, 6*roundness*(1-cosine)/length)
        portions = [_portion(c, trims[i-1] if closed else (trims[i-1] if i else 0),
                             1-trims[i]) for i, c in enumerate(curves)]
        out.moveTo(portions[0][0])
        for i, curve in enumerate(portions):
            out.curveTo(*curve[1:])
            if trims[i]:
                out.qCurveTo(curves[i][3], portions[(i+1) % len(portions)][0])
        out.closePath() if closed else out.endPath()
    result = out.getCommands()
    if not square_corners or roundness == 1:
        return result

    # Shape the interior diagonals of each glyph toward a rounded rectangle.
    # The radial map keeps the four axis extrema fixed, so the control is local
    # to the outline and does not change the glyph advance.
    from fontTools.pens.boundsPen import BoundsPen
    from fontTools.pens.recordingPen import RecordingPen

    bounds = BoundsPen(None)
    parse_path(path, bounds)
    if not bounds.bounds:
        return result
    x0, y0, x1, y1 = bounds.bounds
    cx, cy = (x0+x1)/2, (y0+y1)/2
    rx, ry = (x1-x0)/2, (y1-y0)/2
    if min(rx, ry) < 1e-6:
        return result
    pen = RecordingPen()
    parse_path(result, pen)
    warped = SVGPathPen(None, ntos=lambda n: f"{n:.3f}".rstrip("0").rstrip(".") or "0")
    power = 2+3.5*(1-roundness)
    for operation, points in pen.value:
        changed = []
        for point in points:
            if point is None:
                changed.append(None)
                continue
            x, y = point
            u, v = (x-cx)/rx, (y-cy)/ry
            norm2 = math.hypot(u, v)
            normp = (abs(u)**power+abs(v)**power)**(1/power)
            factor = min(1.3, norm2/normp) if normp > 1e-9 else 1
            changed.append((cx+rx*u*factor, cy+ry*v*factor))
        getattr(warped, operation)(*changed)
    # Nonlinear control-point mapping can overshoot the original extrema.
    # Restore the original ink bounds without changing the glyph advance.
    from fontTools.pens.transformPen import TransformPen

    commands = warped.getCommands()
    measured = BoundsPen(None)
    parse_path(commands, measured)
    if not measured.bounds:
        return result
    u0, v0, u1, v1 = measured.bounds
    if min(u1-u0, v1-v0) < 1e-6:
        return result
    sx, sy = (x1-x0)/(u1-u0), (y1-y0)/(v1-v0)
    fitted = SVGPathPen(None, ntos=lambda n: f"{n:.3f}".rstrip("0").rstrip(".") or "0")
    parse_path(commands, TransformPen(fitted, (sx, 0, 0, sy, x0-sx*u0, y0-sy*v0)))
    return fitted.getCommands()


def unit_value(value, name):
    if (isinstance(value, bool) or not isinstance(value, (int, float))
            or not math.isfinite(value) or not 0 <= value <= 1):
        raise ValueError(f"{name} must be a finite number between 0 and 1")
    return value


class ShapeMap:
    """Editable timeline of corner roundness and eligible letter joins."""

    def __init__(self, points):
        if not isinstance(points, list) or not 2 <= len(points) <= 64:
            raise ValueError("Shape map requires 2..64 points")
        self.points = []
        for point in points:
            if not isinstance(point, dict):
                raise ValueError("Shape points require at, roundness and joins")
            values = tuple(unit_value(point.get(key), key) for key in ("at", "roundness", "joins"))
            if self.points and values[0] <= self.points[-1][0]:
                raise ValueError("Shape points must have increasing at values")
            self.points.append(values)
        if self.points[0][0] != 0 or self.points[-1][0] != 1:
            raise ValueError("Shape map must start at 0 and end at 1")

    @classmethod
    def read(cls, path):
        import json
        from pathlib import Path

        path = Path(path)
        if path.stat().st_size > 65536:
            raise ValueError("Shape map exceeds 64 KiB")
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict):
            raise ValueError("Shape map must be a JSON object with points")
        return cls(data.get("points"))

    def at(self, progress):
        progress = max(0, min(1, progress))
        for (start, a, b), (end, c, d) in zip(self.points, self.points[1:]):
            if progress <= end:
                t = (progress-start)/(end-start)
                t = t*t*(3-2*t)
                return a+(c-a)*t, b+(d-b)*t
        return self.points[-1][1:]

    def as_dict(self):
        return {"points": [dict(at=at, roundness=r, joins=j) for at, r, j in self.points]}


def writing_scenario(preset="variable", seed=0):
    """Create a synthetic writing schedule readable by both mood and shape maps."""
    import random

    profiles = {
        "deliberate": [(0, .9, .8, .85, .8), (.45, .8, .7, .8, .75), (1, .9, .65, .9, .8)],
        "quick": [(0, .45, .75, .4, .65), (.5, .25, .6, .25, .75), (1, .35, .45, .35, .6)],
        "variable": [(0, .8, .8, .8, .8), (.22, .9, .75, .9, .85), (.48, .3, .65, .3, .6),
                     (.68, .4, .5, .45, .65), (.84, .75, .6, .8, .8), (1, .55, .45, .6, .7)],
    }
    if preset not in profiles:
        raise ValueError("unknown writing scenario")
    rng = random.Random(seed)
    points = []
    for at, care, energy, roundness, joins in profiles[preset]:
        values = [max(0, min(1, v+rng.uniform(-.035, .035))) for v in (care, energy, roundness, joins)]
        points.append(dict(zip(("at", "care", "energy", "roundness", "joins"), (at, *values), strict=True)))
    ShapeMap(points)
    return {"points": points}
