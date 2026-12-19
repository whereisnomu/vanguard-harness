"""Small vector geometry helpers for safe handwritten joins."""
import math
from functools import lru_cache


@lru_cache(maxsize=4096)
def contours(paths):
    """Flatten SVG path data into closed polylines in glyph coordinates."""
    from fontTools.pens.recordingPen import RecordingPen
    from fontTools.svgLib.path import parse_path

    result = []
    for d in paths:
        pen = RecordingPen()
        parse_path(d, pen)
        current = None
        poly = []
        for op, args in pen.value:
            if op == "moveTo":
                if len(poly) > 2:
                    result.append(tuple(poly))
                current = args[0]
                poly = [current]
            elif op == "lineTo":
                current = args[0]
                poly.append(current)
            elif op in ("curveTo", "qCurveTo"):
                controls = [current, *args]
                degree = len(controls) - 1
                steps = 6
                for i in range(1, steps + 1):
                    t = i / steps
                    x = sum(math.comb(degree, j) * (1 - t) ** (degree - j) * t ** j * p[0]
                            for j, p in enumerate(controls))
                    y = sum(math.comb(degree, j) * (1 - t) ** (degree - j) * t ** j * p[1]
                            for j, p in enumerate(controls))
                    poly.append((x, y))
                current = args[-1]
            elif op in ("closePath", "endPath"):
                if len(poly) > 2:
                    result.append(tuple(poly))
                poly = []
                current = None
        if len(poly) > 2:
            result.append(tuple(poly))
    return tuple(result)


def _inverse(matrix):
    a, b, c, d, e, f = matrix
    det = a * d - b * c
    if abs(det) < 1e-12:
        return None
    return (d / det, -b / det, -c / det, a / det,
            (c * f - d * e) / det, (b * e - a * f) / det)


def intersects_ink(point, paths, matrix):
    """Return True if a page-space point lies inside any closed outline of a glyph.

    Every subpath counts as a filled region, including enclosed counters. This is a
    conservative guard: a bridge that crosses a stroke or closes a counter is blocked.
    """
    inverse = _inverse(matrix)
    if inverse is None:
        return False
    x, y = point
    a, b, c, d, e, f = inverse
    lx, ly = a * x + c * y + e, b * x + d * y + f
    for poly in contours(tuple(paths)):
        inside = False
        for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1]):
            if (y1 > ly) != (y2 > ly):
                xint = x1 + (ly - y1) * (x2 - x1) / (y2 - y1)
                if lx < xint:
                    inside = not inside
        if inside:
            return True
    return False


def bridge_blocked(start, end, shapes, margin=0.22):
    """Check whether a bridge between two contact points crosses existing ink.

    ``shapes`` is an iterable of ``(paths, matrix)`` pairs for the joined glyphs.
    Endpoint regions are skipped because a join legitimately touches the glyph edge.
    """
    ax, ay = start[0], start[1]
    bx, by = end[0], end[1]
    for t in (margin, 0.35, 0.5, 0.65, 1 - margin):
        point = (ax + (bx - ax) * t, ay + (by - ay) * t)
        for paths, matrix in shapes:
            if intersects_ink(point, paths, matrix):
                return True
    return False
