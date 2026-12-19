import random

import pytest


def test_small_word_is_enlarged_without_moving_its_baseline():
    pytest.importorskip("fontTools")
    from vanguard.ink_proportions import readable_word

    items = [(["M0 65 L3 65 L3 70 L0 70 Z"], (1, 0, 0, 1, 0, -70), 3, 0, "а"),
             (["M0 65 L3 65 L3 70 L0 70 Z"], (1, 0, 0, 1, 0, -70), 3, 0, "б")]
    result = readable_word(items, "Аб", 20)
    assert result[0][1][3] > 1
    assert result[0][1][3]*70 + result[0][1][5] == pytest.approx(0)
    assert result[0][2] > items[0][2]


def test_capital_te_does_not_repeat_when_distinct_forms_exist():
    pytest.importorskip("fontTools")
    from vanguard.ink_selection import select_forms

    forms = [(["M0 0 L10 0 L10 20 Z"], 10, 20),
             (["M0 0 L12 0 L10 20 Z"], 12, 20)]
    recent = {}
    rng = random.Random(42)
    previous = None
    for _ in range(20):
        chosen = select_forms(["Т"], {"Т": forms}, {}, recent, rng)[0]
        assert chosen != previous
        previous = chosen


def test_math_te_has_distinct_bounded_forms():
    pytest.importorskip("fontTools")
    from vanguard.ink_math_forms import math_te_forms, select_math_form

    original = [(["M0 0 L40 0 L40 4 L22 4 L22 70 L18 70 L18 4 L0 4 Z"], 45, 70)]
    forms = math_te_forms(original)
    assert len({tuple(form[0]) for form in forms}) == 4
    rng = random.Random(7)
    previous = None
    for _ in range(10):
        chosen = select_math_form(forms, rng, previous)
        assert tuple(chosen[0]) != previous
        previous = tuple(chosen[0])


def test_joined_word_gets_a_small_height_boost():
    pytest.importorskip("fontTools")
    from vanguard.ink_proportions import readable_word

    items = [(["M0 10 L80 10 L80 70 L0 70 Z"], (1, 0, 0, 1, 0, -70), 80, 0, "ность")]
    assert readable_word(items, "ность", 20)[0][1][3] == pytest.approx(1.08)
