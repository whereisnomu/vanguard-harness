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
