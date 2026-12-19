import random

from vanguard.ink_selection import select_forms
from vanguard.ink_strokes import bowed_line


def test_word_selection_prefers_compatible_contacts_and_varies():
    def form(y, advance=40):
        return ([f"M1 {y} L39 {y} L39 {y+1} L1 {y+1} Z"], advance, 70)

    bank = {"а": [form(70)], "б": [form(70), form(53)], "в": [form(70)]}
    style = {"breaks": .2, "pairs": {}}
    selected = [select_forms(["а", "б", "в"], bank, style, {}, random.Random(seed))[1]
                for seed in range(60)]
    assert selected.count(bank["б"][0]) > 50
    assert selected == [select_forms(["а", "б", "в"], bank, style, {}, random.Random(seed))[1]
                        for seed in range(60)]


def test_pen_trace_keeps_anchors_and_stays_near_line():
    points = bowed_line((0, 0), (200, 0), random.Random(4), anchors=[(75, 0)],
                        roughness=3, profile=[0, 1, -1, 0])
    assert points[0] == (0, 0)
    assert (75, 0) in points
    assert points[-1] == (200, 0)
    assert max(abs(y) for _, y in points) < 10
    assert any(abs(y) > .05 for _, y in points)
