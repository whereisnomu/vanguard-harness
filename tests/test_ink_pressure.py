import math

import pytest

from vanguard.ink_flow import InkFlow, pressure_outline


def test_baseline_changes_smoothly_within_each_line():
    def sample():
        flow = InkFlow(42)
        lines = []
        for _ in range(8):
            flow.next_line()
            lines.append([flow.baseline(x, 24) for x in range(31, 551, 4)])
        return lines

    lines = sample()
    assert lines == sample()
    assert len({tuple(row) for row in lines}) == len(lines)
    assert all(abs(v) <= 24*.18 for row in lines for v in row)
    assert all(abs(a-b) < .7 for row in lines for a, b in zip(row, row[1:]))
    assert max(max(row)-min(row) for row in lines) > 2


def test_pressure_changes_contour_width_and_preserves_a_closed_counter():
    pytest.importorskip("fontTools")
    from vanguard.ink_geometry import contours

    path = "M0 0 L40 0 L40 40 L0 40 Z M10 10 L10 30 L30 30 L30 10 Z"
    changed = pressure_outline(path, .8, 1.0)
    assert changed != path
    assert changed == pressure_outline(path, .8, 1.0)
    polys = contours((changed,))
    assert len(polys) == 2
    assert all(math.isfinite(v) for poly in polys for p in poly for v in p)
    assert all(-2 <= v <= 42 for poly in polys for p in poly for v in p)


def test_diagram_nib_pressure_is_continuous_and_reproducible():
    import random

    from vanguard.ink_strokes import nib_profile

    points = [(0, 0), (200, 0), (200, 200)]
    detail = {"widths": [1, .7, 1.4, 1], "tones": [1, .8, 1.1, 1]}
    profile = nib_profile(points, random.Random(12), detail)
    assert profile == nib_profile(points, random.Random(12), detail)
    assert max(profile["widths"])-min(profile["widths"]) > .25
    assert all(.52 <= v <= 1.65 for v in profile["widths"])
    assert all(.75 <= v <= 1.22 for v in profile["tones"])


def test_handwritten_diagram_stroke_has_ink_body_and_core():
    import random

    from vanguard.ink_strokes import handwritten_ink

    points = [(0, 0), (80, 2), (160, -1), (240, 0)]
    paths = handwritten_ink(points, 2.5, random.Random(7))
    assert len(paths) > 2
    assert paths[0][1] == "#273963"
    assert all(path.startswith("M") and path.endswith("Z") for path, _ in paths)
