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

def test_word_spacing_reduces_join_errors_with_bounded_shifts():
    from vanguard.ink_spacing import position_offsets

    contacts = [(None, (10, 0, 0)), ((13, 1, 0), (23, 1, 0)),
                ((26, 2, 0), None)]
    shifts = position_offsets(contacts, [True, True], 20)
    assert shifts[0] == (0, 0)
    assert all(abs(x) <= 1.8 and abs(y) <= 1 for x, y in shifts)
    for i in range(2):
        before = abs(contacts[i+1][0][0]-contacts[i][1][0]-.9)
        after = abs(contacts[i+1][0][0]+shifts[i+1][0]
                    - contacts[i][1][0]-shifts[i][0]-.9)
        assert after < before
    assert position_offsets(contacts, [False, False], 20) == [(0, 0)]*3


def test_word_spacing_rejects_invalid_input():
    import pytest
    from vanguard.ink_spacing import position_offsets

    with pytest.raises(ValueError):
        position_offsets([], [True], 20)

def test_axis_ticks_follow_the_drawn_trace_in_both_directions():
    from vanguard.ink_strokes import axis_position

    assert axis_position([(0, 0), (5, 2), (10, 0)], 2.5, 0) == (2.5, 1)
    assert axis_position([(4, 10), (6, 5), (4, 0)], 2.5, 1) == (5, 2.5)

def test_thinning_retains_a_narrow_join_and_a_hole():
    from vanguard.ink_thinning import thin_pixels

    left = {(x, y) for x in range(1, 7) for y in range(1, 7)
            if x in (1, 2, 5, 6) or y in (1, 2, 5, 6)}
    right = {(x, y) for x in range(10, 16) for y in range(1, 7)}
    original = left | right | {(x, 3) for x in range(6, 11)}
    result = thin_pixels(original, 1)
    assert 0 < len(result) < len(original)
    assert (3, 3) not in result
    seen = {next(iter(result))}
    pending = list(seen)
    while pending:
        x, y = pending.pop()
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                point = x+dx, y+dy
                if point in result and point not in seen:
                    seen.add(point)
                    pending.append(point)
    assert seen == result

def test_sampled_trace_keeps_anchors_and_uses_ink_tones():
    from vanguard.ink_strokes import ink_core

    points = bowed_line((0, 0), (200, 0), random.Random(5), anchors=[(80, 0)],
                        roughness=3, profile=[0, 1, 0, -1, 0], profile_scale=1.5)
    assert points[0] == (0, 0)
    assert (80, 0) in points
    assert points[-1] == (200, 0)
    assert max(abs(y) for _, y in points) <= 3
    shades = ink_core(points, .7, random.Random(4),
                      {"widths": [1, 1, 1], "tones": [.75, 1, 1.25]},
                      "#162858", "#344571")
    assert len(shades) >= 2
    assert len({color for _, color in shades}) > 1

def test_measured_line_bends_smoothly_between_exact_anchors():
    points = bowed_line((0, 0), (400, 0), random.Random(12), anchors=[(150, 0)],
                        roughness=5, profile=[0]*65, profile_scale=1.5)
    assert points[0] == (0, 0)
    assert (150, 0) in points
    assert points[-1] == (400, 0)
    assert 1.5 < max(abs(y) for _, y in points) <= 5
    assert all(abs(y) <= 5 for _, y in points)

def test_contact_uses_outer_letter_of_a_connected_pair():
    from vanguard.ink_style import stroke_contact

    paths = ["M4 55 L30 55 L30 74 L4 74 Z",
             "M50 55 L80 55 L80 74 L50 74 Z",
             "M100 60 L102 60 L102 62 L100 62 Z"]
    assert stroke_contact(paths, (1, 0, 0, 1, 0, 0), 0)[0] < 10
    assert 74 < stroke_contact(paths, (1, 0, 0, 1, 0, 0), 1)[0] <= 80
