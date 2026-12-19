"""Conservative checks for easily confused handwritten math forms."""
from functools import lru_cache
import math


def _area(poly):
    return sum(x*y2 - x2*y for (x, y), (x2, y2) in zip(poly, poly[1:] + poly[:1])) / 2


def _contains(poly, point):
    x, y = point
    inside = False
    for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1]):
        if (y1 > y) != (y2 > y) and x < x1 + (y-y1)*(x2-x1)/(y2-y1):
            inside = not inside
    return inside


@lru_cache(maxsize=2048)
def _has_counter(paths):
    from .ink_geometry import contours

    for path in paths:
        polygons = contours((path,))
        areas = [_area(poly) for poly in polygons]
        for i, outer in enumerate(polygons):
            for j, inner in enumerate(polygons):
                if (areas[i]*areas[j] < 0 and abs(areas[j]) >= abs(areas[i])*.04
                        and _contains(outer, inner[0])):
                    return True
    return False


def math_forms(key, options):
    """Prefer open threes so a closed loop cannot be mistaken for an eight."""
    if key != "3" or len(options) < 2:
        return options
    open_forms = [form for form in options if not _has_counter(tuple(form[0]))]
    return open_forms or options

def select_math_form(options, rng, previous=None):
    """Avoid consecutive copies of the same outline, including duplicate bank entries."""
    unique = {}
    for form in options:
        unique.setdefault(tuple(form[0]), form)
    alternatives = [form for outline, form in unique.items() if outline != previous]
    return rng.choice(alternatives or list(unique.values()))


@lru_cache(maxsize=256)
def _te_variants(paths):
    from fontTools.pens.boundsPen import BoundsPen
    from fontTools.pens.recordingPen import RecordingPen
    from fontTools.pens.svgPathPen import SVGPathPen
    from fontTools.svgLib.path import parse_path

    bounds = BoundsPen(None)
    for path in paths:
        parse_path(path, bounds)
    if not bounds.bounds:
        return (paths,)
    x0, y0, x1, y1 = bounds.bounds
    width, height = x1-x0, y1-y0
    if min(width, height) <= 0:
        return (paths,)
    variants = [paths]
    for bend, spread, tilt in ((.09, -.12, .09), (-.10, .12, -.08), (.06, .08, .04)):
        changed = []
        for path in paths:
            pen = RecordingPen()
            parse_path(path, pen)
            output = SVGPathPen(None)
            for operation, points in pen.value:
                adjusted = []
                for point in points:
                    if point is None:
                        adjusted.append(None)
                        continue
                    x, y = point
                    u, v = (x-x0)/width, (y-y0)/height
                    top = (1-v)**3
                    adjusted.append((x + width*(bend*math.sin(math.pi*v) + spread*(u-.5)*top),
                                     y + height*tilt*(u-.5)*top))
                getattr(output, operation)(*adjusted)
            changed.append(output.getCommands())
        variants.append(tuple(changed))
    return tuple(variants)


def math_te_forms(options):
    """Provide bounded crossbar and stem variants when a math T has one source form."""
    result = list(options)
    for paths, advance, baseline in options[:2]:
        for variant in _te_variants(tuple(paths))[1:]:
            result.append((list(variant), advance, baseline))
    return result
