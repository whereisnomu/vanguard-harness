"""Bounded word-level proportions learned from annotated Cyrillic samples."""
from functools import lru_cache
import math
import re
import statistics


@lru_cache(maxsize=8192)
def _bounds(path):
    from fontTools.pens.boundsPen import BoundsPen
    from fontTools.svgLib.path import parse_path

    pen = BoundsPen(None)
    parse_path(path, pen)
    return pen.bounds


def _word_extent(items):
    left, right, cursor = math.inf, -math.inf, 0
    for paths, matrix, advance, _, key in items:
        if key.isalpha() and not key.isascii():
            a, _, c, _, e, _ = matrix
            for path in paths:
                box = _bounds(path)
                if box:
                    x0, y0, x1, y1 = box
                    xs = [a*x+c*y+e+cursor for x in (x0, x1) for y in (y0, y1)]
                    left, right = min(left, *xs), max(right, *xs)
        cursor += advance
    return (left, right) if right > left else None


def correct_word(items, word, size, widths):
    """Adjust a whole word gently, keeping its joins and vertical coordinates together."""
    match = re.fullmatch(r"([а-яё]{3,16})[.,!?;:…]*", word)
    if not match or not widths or size <= 0:
        return items
    letters = match[1]
    if sum(c in widths for c in letters) < .8*len(letters):
        return items
    values = [widths.get(c, .65) for c in letters]
    if any(not isinstance(v, (int, float)) or not math.isfinite(v) or not .25 <= v <= 1.45
           for v in values):
        return items
    extent = _word_extent(items)
    if not extent:
        return items
    left, right = extent
    expected = sum(values)*size*1.16*.31
    factor = 1 + .85*(max(.85, min(1.15, expected/(right-left)))-1)
    if abs(factor-1) < .005:
        return items
    result = []
    for paths, (a, b, c, d, e, f), advance, jitter, key in items:
        result.append((paths, (factor*a, b, factor*c, d, factor*e, f), advance*factor, jitter, key))
    return result


def readable_word(items, word, size):
    """Gently enlarge undersized Cyrillic words using their visible ink bounds."""
    match = re.fullmatch(r"([А-Яа-яЁё]{2,16})[.,!?;:…]*", word)
    if not match or size <= 0:
        return items
    left = top = math.inf
    right = bottom = -math.inf
    cursor = 0
    body_heights = []
    for paths, (a, b, c, d, e, f), advance, jitter, key in items:
        if key.isalpha() and not key.isascii():
            ys = []
            for path in paths:
                box = _bounds(path)
                if box:
                    x0, y0, x1, y1 = box
                    for x in (x0, x1):
                        for y in (y0, y1):
                            px, py = a*x+c*y+e+cursor, b*x+d*y+f+jitter
                            left, right = min(left, px), max(right, px)
                            top, bottom = min(top, py), max(bottom, py)
                            ys.append(py)
            if key.lower() in "аевзиклмнопрстхчшэюя" and len(key) == 1 and ys:
                body_heights.append(max(ys)-min(ys))
        cursor += advance
    if right <= left or bottom <= top:
        return items
    sx = min(1.18, max(1, .30*size*len(match[1])/(right-left)))
    body = statistics.median(body_heights) if body_heights else None
    # A joined crop can contain a tall loop while its letter bodies remain small.
    joined_floor = 1.08 if any(len(key) > 1 and key.isalpha() for *_, key in items) else 1
    sy = min(1.28, max(joined_floor, .49*size/body if body else .57*size/(bottom-top)))
    if sx == sy == 1:
        return items
    return [(paths, (sx*a, sy*b, sx*c, sy*d, sx*e, sy*f), advance*sx, jitter*sy, key)
            for paths, (a, b, c, d, e, f), advance, jitter, key in items]


def readable_atlas(items, size, atlas_keys):
    """Keep whole-word and phrase specimens at the surrounding text's visual size."""
    if len(items) != 1 or size <= 0 or items[0][4] not in atlas_keys:
        return items
    paths, (a, b, c, d, e, f), advance, jitter, key = items[0]
    if len(key) < 3:
        return items
    points = []
    for path in paths:
        box = _bounds(path)
        if box:
            x0, y0, x1, y1 = box
            points.extend((a*x+c*y+e, b*x+d*y+f) for x in (x0, x1) for y in (y0, y1))
    if not points:
        return items
    width = max(x for x, _ in points)-min(x for x, _ in points)
    top = min(y for _, y in points)
    letters = sum(char.isalpha() for char in key)
    sx = min(1.25, max(1, .32*size*letters/max(width, 1)))
    sy = min(2.1, max(1, .86*size/max(-top, 1)))
    return [(paths, (sx*a, sy*b, sx*c, sy*d, sx*e, sy*f), advance*sx, jitter*sy, key)]


def readable_keys(bank):
    """Exclude unusually compressed whole-word crops when individual letters exist."""
    widths = {key: statistics.median(form[1] for form in forms)
              for key, forms in bank.items()
              if len(key) == 1 and key.isalpha() and not key.isascii() and forms}
    keys = []
    for key, forms in bank.items():
        if (len(key) >= 3 and key.isalpha() and not key.isascii()
                and all(char in widths for char in key) and forms):
            expected = sum(widths[char] for char in key)
            actual = statistics.median(form[1] for form in forms)
            if expected > 0 and not .72 <= actual / expected <= 1.35:
                continue
        keys.append(key)
    return keys
