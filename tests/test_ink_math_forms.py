import random
from types import SimpleNamespace

import pytest

from vanguard import handwriting


def test_math_three_avoids_closed_counter_when_open_form_exists(monkeypatch):
    pytest.importorskip("fontTools")
    open_form = (["M0 0 H20 V30 H0 Z"], 30, 30)
    loop_form = (["M0 0 H20 V30 H0 Z M5 5 V25 H15 V5 Z"], 30, 30)
    shape = SimpleNamespace(rects=[], width=20, height=20, depth=0)
    monkeypatch.setattr(handwriting, "_math_symbols", lambda value, size: (shape, [("3", 20, 0, 0)]))
    choices = []
    def pick(key, options):
        choices.extend(options)
        return options[-1]
    import random
    assert handwriting._ink_math("3", 20, {"3": [open_form, loop_form]}, random.Random(1), pick)
    assert choices == [open_form]


def test_math_three_keeps_available_forms_when_all_have_counters(monkeypatch):
    pytest.importorskip("fontTools")
    loop_form = (["M0 0 H20 V30 H0 Z M5 5 V25 H15 V5 Z"], 30, 30)
    shape = SimpleNamespace(rects=[], width=20, height=20, depth=0)
    monkeypatch.setattr(handwriting, "_math_symbols", lambda value, size: (shape, [("3", 20, 0, 0)]))
    choices = []
    def pick(key, options):
        choices.extend(options)
        return options[0]
    import random
    assert handwriting._ink_math("3", 20, {"3": [loop_form]}, random.Random(1), pick)
    assert choices == [loop_form]


def test_handwritten_multiplication_dot_does_not_require_a_bank_glyph():
    pytest.importorskip("matplotlib")
    pytest.importorskip("fontTools")
    from vanguard.handwriting import _ink_math, _math_symbols

    value = r"2\cdot3"
    _, symbols = _math_symbols(value, 24)
    bank = {key: [(["M4 40 L20 40 L20 75 L4 75 Z"], 24, 75)]
            for key, *_ in symbols if key != "⋅"}
    result = _ink_math(value, 24, bank, random.Random(2), lambda key, opts: opts[0])
    assert result is not None

def test_math_form_selection_avoids_the_same_outline_when_possible():
    import random

    from vanguard.ink_math_forms import select_math_form

    a = (["M1 1 L2 2 Z"], 20, 75)
    duplicate = (["M1 1 L2 2 Z"], 21, 75)
    b = (["M2 1 L3 2 Z"], 20, 75)
    rng = random.Random(7)
    for _ in range(30):
        assert select_math_form([a, duplicate, b], rng, tuple(a[0])) == b
