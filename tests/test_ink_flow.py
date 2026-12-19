import pytest

from vanguard.ink_flow import InkFlow, vary_outline


def test_flow_is_reproducible_bounded_and_changes_across_lines():
    def sample():
        flow = InkFlow(17)
        values = []
        for _ in range(20):
            flow.next_line()
            for _ in range(10):
                values.append(flow.word())
        return values

    a = sample()
    assert a == sample()
    assert len(set(a)) > 100
    assert all(.91 <= sx <= 1.09 and .915 <= sy <= 1.085 and abs(lean) <= .093
               and abs(offset) <= 2.3 for sx, sy, lean, offset in a)


def test_outline_variation_preserves_valid_paths_and_is_bounded():
    pytest.importorskip("fontTools")
    from vanguard.ink_reference import outline_bounds

    path = "M4 40 Q20 35 30 55 L25 75 L4 75 Z"
    changed = vary_outline(path, 40, 75, .7, .8)
    before, after = outline_bounds((path,)), outline_bounds((changed,))
    assert changed != path
    assert all(abs(a-b) < 2 for a, b in zip(before, after, strict=True))
    assert changed == vary_outline(path, 40, 75, .7, .8)

def test_natural_ink_requires_style_and_is_reproducible():
    from vanguard.handwriting import layout

    bank = {"а": [(["M4 45 Q20 40 24 75 L4 75 Z"], 30, 75)]}
    doc = {"title": "ааа", "blocks": []}
    style = {"width": 1, "space": 1, "slopes": [0], "breaks": .2}
    with pytest.raises(ValueError, match="style"):
        layout(doc, bank, natural_ink=True)
    first = layout(doc, bank, seed=7, style=style, natural_ink=True)
    assert first == layout(doc, bank, seed=7, style=style, natural_ink=True)
    assert any(len(item) == 3 for item in first[0])
