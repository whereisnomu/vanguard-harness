import math

import pytest

from vanguard.ink_carnot import CarnotCycle, graph


def test_cycle_closes_and_obeys_isotherms_and_adiabats():
    cycle = CarnotCycle(588, 323.4, 4/3)
    states = cycle.states
    assert len(states) == 4
    for i, (volume, pressure) in enumerate(states):
        assert cycle.pressure(i, volume) == pytest.approx(pressure)
        next_volume, next_pressure = states[(i+1) % 4]
        assert cycle.pressure(i, next_volume) == pytest.approx(next_pressure)
    for i in (0, 2):
        v, p = states[i]
        end, _ = states[(i+1) % 4]
        middle = (v+end)/2
        assert cycle.pressure(i, middle)*middle == pytest.approx(p*v)
    for i in (1, 3):
        v, p = states[i]
        end, _ = states[(i+1) % 4]
        middle = (v+end)/2
        assert cycle.pressure(i, middle)*middle**cycle.gamma == pytest.approx(p*v**cycle.gamma)


@pytest.mark.parametrize("values", [(0, 1, 1.4), (300, 400, 1.4), (300, 300, 1.4),
                                    (400, 300, 1), (400, 300, math.nan), (math.inf, 300, 1.4)])
def test_invalid_cycles_are_rejected(values):
    with pytest.raises(ValueError):
        CarnotCycle(*values)


def test_graph_is_reproducible_and_contains_four_paths():
    pytest.importorskip("matplotlib")
    first = graph(588, 323.4, 4/3, seed=32)
    assert first == graph(588, 323.4, 4/3, seed=32)
    assert len(first) > 15
    assert all(isinstance(item[0], str) and len(item[1]) == 6 for item in first)


def test_carnot_cli_exports_a_separate_labeled_page(tmp_path):
    pytest.importorskip("matplotlib")
    pytest.importorskip("fontTools")
    from vanguard.cli import main

    bank = tmp_path / "bank.svg"
    bank.write_text('<svg xmlns="http://www.w3.org/2000/svg"><symbol data-text="а">'
                    '<path d="M4 50 L30 50 L30 75 L4 75 Z"/></symbol></svg>', encoding="utf-8")
    document = tmp_path / "document.json"
    document.write_text('{"title":"а","blocks":[{"text":"а"}]}', encoding="utf-8")
    args = ["document", "handwriting", str(document), "--glyphs", str(bank), "--format", "svg"]
    assert main(args + ["--output", str(tmp_path / "result"), "--carnot", "588", "323.4", "1.33333"]) == 0
    assert (tmp_path / "result-001.svg").exists()
    assert (tmp_path / "result-002.svg").exists()
    assert main(args + ["--output", str(tmp_path / "invalid"), "--carnot", "300", "400", "1.4"]) != 0
    assert not list(tmp_path.glob("invalid*"))

def test_pen_curve_is_bounded_and_preserves_end_states():
    import random
    from vanguard.ink_carnot import _pen_curve

    original = [(i, 0) for i in range(31)]
    drawn = _pen_curve(original, [4, -4, 4], random.Random(42))
    assert drawn[0] == original[0] and drawn[-1] == original[-1]
    assert drawn != original
    assert max(abs(y) for _, y in drawn) <= 1.3
    assert drawn == _pen_curve(original, [4, -4, 4], random.Random(42))


def test_curve_variation_respects_nearby_legs():
    from vanguard.ink_carnot import _bounded_curve

    original = [(0, 0), (5, 0), (10, 0)]
    drawn = [(0, 0), (5, 4), (10, 0)]
    neighbor = [(0, 1), (10, 1)]
    bounded = _bounded_curve(original, drawn, [neighbor])
    assert bounded[0] == original[0] and bounded[-1] == original[-1]
    assert bounded[1] == pytest.approx((5, .22))


def test_diagram_labels_prefer_available_handwriting(monkeypatch):
    from vanguard import handwriting

    marker = "M0 0 L1 0 L1 1 Z"
    def handwritten_math(value, size, bank, rng, pick):
        return ([(marker, (1, 0, 0, 1, 0, 0))], 12, 10, 0)

    monkeypatch.setattr(handwriting, "_ink_math", handwritten_math)
    page = graph(588, 323.4, 4/3, bank={"1": [(["M0 0 L1 0 L1 1 Z"], 10, 10)]}, seed=9)
    assert any(item[0] == marker for item in page)
