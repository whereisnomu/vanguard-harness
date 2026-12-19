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
