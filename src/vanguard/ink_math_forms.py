"""Conservative checks for easily confused handwritten math forms."""
from functools import lru_cache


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
