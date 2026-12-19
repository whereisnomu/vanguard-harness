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


def test_mood_map_interpolates_and_round_trips(tmp_path):
    import json

    from vanguard.ink_pace import MoodMap

    mood = MoodMap.generated(19)
    assert mood.as_dict() == MoodMap.generated(19).as_dict()
    assert mood.as_dict() != MoodMap.generated(20).as_dict()
    source = tmp_path / "mood.json"
    source.write_text(json.dumps(mood.as_dict()), encoding="utf-8")
    assert MoodMap.read(source).points == mood.points
    assert mood.at(0) == mood.points[0][1:]
    assert mood.at(1) == pytest.approx(mood.points[-1][1:])
    assert mood.at(.5) != mood.at(.1)
    assert "Карта манеры письма" in mood.svg()


@pytest.mark.parametrize("points", [[], [{"at": 0, "care": 1, "energy": 1}],
    [{"at": 0, "care": 2, "energy": 0}, {"at": 1, "care": 0, "energy": 0}],
    [{"at": .1, "care": 1, "energy": 1}, {"at": 1, "care": 0, "energy": 0}],
    [{"at": 0, "care": 1, "energy": 1}, {"at": 0, "care": 0, "energy": 0}]])
def test_invalid_mood_maps_are_rejected(points):
    from vanguard.ink_pace import MoodMap

    with pytest.raises(ValueError):
        MoodMap(points)


def test_mood_changes_writing_without_changing_the_seed():
    from vanguard.handwriting import layout
    from vanguard.ink_pace import MoodMap

    bank = {"а": [(["M4 45 Q20 40 24 75 L4 75 Z"], 30, 75)]}
    doc = {"title": "ааа аа", "blocks": [{"text": "ааа аа ааа"}]}
    style = {"width": 1, "space": 1, "slopes": [0], "breaks": .2}
    def constant(care):
        return MoodMap([dict(at=t, care=care, energy=.5) for t in (0, 1)])
    careful = layout(doc, bank, seed=7, style=style, natural_ink=True, mood_map=constant(1))
    rushed = layout(doc, bank, seed=7, style=style, natural_ink=True, mood_map=constant(0))
    assert careful != rushed
    with pytest.raises(ValueError, match="natural ink"):
        layout(doc, bank, style=style, mood_map=constant(1))


def test_cli_exports_and_reuses_mood_map(tmp_path):
    import json
    import xml.etree.ElementTree as ET

    pytest.importorskip("matplotlib")
    pytest.importorskip("PIL")
    pytest.importorskip("fontTools")
    from vanguard.cli import main

    ns = "http://www.w3.org/2000/svg"
    root = ET.Element(f"{{{ns}}}svg", {"data-style": json.dumps(
        {"width": 1, "space": 1, "slopes": [0], "breaks": .2})})
    symbol = ET.SubElement(root, f"{{{ns}}}symbol", {"data-text": "а"})
    ET.SubElement(symbol, f"{{{ns}}}path", {"d": "M4 50 L30 50 L30 75 L4 75 Z"})
    bank = tmp_path / "bank.svg"
    ET.ElementTree(root).write(bank, encoding="utf-8")
    doc = tmp_path / "doc.json"
    doc.write_text('{"title":"ааа","blocks":[{"text":"ааа аа"}]}', encoding="utf-8")
    args = ["document", "handwriting", str(doc), "--glyphs", str(bank), "--style", str(bank),
            "--natural-ink", "--ink-report", "--format", "svg", "--dpi", "72"]
    first, second = tmp_path / "first", tmp_path / "second"
    assert main(args + ["--output", str(first)]) == 0
    mood = tmp_path / "first-mood-map.json"
    assert (tmp_path / "first-mood-map.svg").is_file()
    assert main(args + ["--output", str(second), "--mood-map", str(mood)]) == 0
    assert (tmp_path / "first.svg").read_bytes() == (tmp_path / "second.svg").read_bytes()
    report = json.loads((tmp_path / "second-ink-report.json").read_text(encoding="utf-8"))
    assert report["writing_mood"] == json.loads(mood.read_text(encoding="utf-8"))
