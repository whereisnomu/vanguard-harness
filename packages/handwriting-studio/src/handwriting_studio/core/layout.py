"""Pure, versioned geometry for printable handwriting worksheets.

Coordinates are SVG user units on an A4 portrait page. No files are read here.
"""

from hashlib import sha256
from html import escape
import json

VERSION = 1
WIDTH, HEIGHT = 595, 842
# Unequal corner marks allow orientation to be checked after a photograph is rotated.
MARKS = ((18, 18, 14), (577, 18, 10), (577, 824, 12), (18, 824, 8))
LOWER = "абвгдеёжзийклмнопрстуфхцчшщъыьэюя"
UPPER = LOWER.upper()
DIGITS = "0123456789"
MATH_LETTERS = "xyzXYZabcntk"
SYMBOLS = tuple("+-=()[]/:;,.!?%") + ("π", "Δ", "η", "×", "÷", "≈", "²", "₁", "₍", "₎")
PAIRS = (
    "ст",
    "но",
    "то",
    "на",
    "ен",
    "ов",
    "пр",
    "по",
    "ре",
    "ни",
    "ли",
    "ра",
    "го",
    "дж",
    "ля",
    "га",
    "аз",
    "ть",
    "ый",
)
EXTENDED_MATH = "defghijlmopqrsuvwABCDEFGHIJKLMNOPQRSTUVWαβγδεθλμνρστφωΩΓΛΣΦ" + "∫∑√∂∞≤≥±·°∝∈∪∩→←∇∥"
WORDS = ("газ", "джоуль", "тепло", "ответ", "масса", "КПД", "Карно", "энергия")
COLUMNS, ROWS = 6, 8


def _digest(value):
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return sha256(raw.encode("utf-8")).hexdigest()


def make_layout(*, set_name="full", repeats=1):
    """Return a JSON-compatible cell map. Repeats are independent observations."""
    if set_name not in ("basic", "full") or type(repeats) is not int or not 1 <= repeats <= 4:
        raise ValueError("Expected basic/full set and 1..4 repeats")
    keys = list(LOWER) + list(DIGITS) + list(MATH_LETTERS) + list(SYMBOLS) + list(dict.fromkeys(PAIRS))
    if set_name == "full":
        keys += list(UPPER) + list(WORDS) + list(EXTENDED_MATH)
    pages = []
    for key in keys:
        for _ in range(repeats):
            index = sum(len(page["cells"]) for page in pages)
            if index % (COLUMNS * ROWS) == 0:
                pages.append({"number": len(pages) + 1, "cells": []})
            page = pages[-1]
            slot = index % (COLUMNS * ROWS)
            x, y = 42 + (slot % COLUMNS) * 85, 114 + (slot // COLUMNS) * 82
            page["cells"].append(
                {
                    "id": f"p{page['number']:03d}-c{slot + 1:02d}",
                    "text": key,
                    "box": [x + 4, y + 20, x + 80, y + 77],
                    "baseline": y + 59,
                    "x_height": 24,
                }
            )
    layout = {
        "version": VERSION,
        "set": set_name,
        "repeats": repeats,
        "canvas": [WIDTH, HEIGHT],
        "marks": [list(mark) for mark in MARKS],
        "pages": pages,
    }
    return {**layout, "sha256": _digest(layout)}


def validate_layout(layout):
    """Accept only the canonical map, including its geometry and labels."""
    if not isinstance(layout, dict):
        raise ValueError("Expected a worksheet map")
    expected = make_layout(set_name=layout.get("set"), repeats=layout.get("repeats"))
    if layout != expected:
        raise ValueError("Worksheet map differs from the canonical version")
    return expected


def worksheet_svg(layout, page_number):
    """Return one self-contained printable SVG page as text."""
    layout = validate_layout(layout)
    if type(page_number) is not int or not 1 <= page_number <= len(layout["pages"]):
        raise ValueError("Invalid page number")
    page = layout["pages"][page_number - 1]
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="210mm" height="297mm" viewBox="0 0 595 842">',
        '<rect width="595" height="842" fill="white"/>',
    ]
    for x, y, size in MARKS:
        parts.append(
            f'<rect x="{x - size / 2:g}" y="{y - size / 2:g}" width="{size}" height="{size}" fill="black"/>'
        )
    parts += [
        '<g font-family="Arial, DejaVu Sans, sans-serif" fill="#172536">',
        '<text x="42" y="46" font-size="19">Образцы почерка</text>',
        f'<text x="552" y="46" text-anchor="end" font-size="12">Лист {page_number} / {len(layout["pages"])}</text>',
        '<text x="42" y="70" font-size="11">Пиши от руки в светлой рамке. Сканируй весь лист с чёрными метками.</text>',
        '<text x="42" y="88" font-size="11">Можно писать привычно. Не обводи образец и не заходи на подпись.</text>',
    ]
    for cell in page["cells"]:
        x, y, r, b = cell["box"]
        baseline = cell["baseline"]
        parts.append(f'<text x="{x}" y="{y - 4}" font-size="11">{escape(cell["text"])}</text>')
        parts.append(
            f'<rect x="{x - 2}" y="{y - 2}" width="{r - x + 4}" height="{b - y + 4}" fill="none" stroke="#d5e0eb" stroke-width="0.7"/>'
        )
        parts.append(
            f'<path d="M{x} {baseline} H{r} M{x} {baseline - cell["x_height"]} H{r}" fill="none" stroke="#d5e0eb" stroke-width="0.5"/>'
        )
    parts += ["</g>", "</svg>"]
    return "\n".join(parts) + "\n"
