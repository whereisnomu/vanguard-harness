import math

import pytest


@pytest.mark.parametrize("level", [0, 25, 50, 75, 100])
def test_care_scale_is_bounded_and_round_trips(level):
    from vanguard.ink_care import CareStyle
    from vanguard.ink_pace import MoodMap

    style = CareStyle.from_percent(level)
    assert style.care == pytest.approx(level / 100)
    assert .92 - 1e-9 <= style.width <= 1.14 + 1e-9
    assert .92 <= style.height <= 1.06
    assert abs(style.lean) <= .14
    assert .15 <= style.outline <= 2.4
    mood = MoodMap.constant_care(level)
    assert mood.at(.4) == pytest.approx((level / 100, .65))


@pytest.mark.parametrize("level", [-1, 101, math.nan, math.inf, True])
def test_invalid_care_levels_are_rejected(level):
    from vanguard.ink_care import CareStyle

    with pytest.raises(ValueError, match="care level"):
        CareStyle.from_percent(level)


def test_care_level_changes_letter_shapes_with_same_seed():
    from vanguard.handwriting import layout
    from vanguard.ink_pace import MoodMap

    bank = {"а": [(["M4 45 Q20 40 24 75 L4 75 Z"], 30, 75)]}
    doc = {"title": "ааа аа", "blocks": [{"text": "ааа аа ааа"}]}
    style = {"width": 1, "space": 1, "slopes": [0], "breaks": .2}

    def render(level):
        return layout(doc, bank, seed=7, style=style, natural_ink=True,
                      mood_map=MoodMap.constant_care(level))

    assert render(0) == render(0)
    assert render(0) != render(100)


def test_neat_scale_favors_consistent_available_proportions():
    import random

    pytest.importorskip("fontTools")
    from vanguard.ink_selection import select_forms

    forms = [([f"M4 {top} L30 {top} L30 75 L4 75 Z"], 35, 75) for top in (10, 40, 60)]
    bank = {"а": forms}

    def central_count(care):
        return sum(select_forms(["а"], bank, {}, {}, random.Random(seed), care=care)[0] == forms[1]
                   for seed in range(150))

    assert central_count(1) > central_count(0) + 35


def test_scale_changes_contour_and_preserves_baseline_contact():
    pytest.importorskip("fontTools")
    from vanguard.ink_care import CareStyle, care_outline

    path = "M4 45 Q20 35 30 55 L25 75 L4 75 Z"
    assert care_outline(path, 40, 75, 1, .7) == path
    loose = care_outline(path, 40, 75, 0, .7)
    assert loose != path
    assert loose == care_outline(path, 40, 75, 0, .7)
    assert CareStyle.from_percent(0).width / CareStyle.from_percent(100).width > 1.2


def test_care_level_requires_natural_ink_and_excludes_map():
    from vanguard.handwriting import generate_handwriting

    with pytest.raises(ValueError, match="natural-ink"):
        generate_handwriting("missing", "missing", "out", ["pdf"], care_level=50)
    with pytest.raises(ValueError, match="care-level.*mood-map"):
        generate_handwriting("missing", "missing", "out", ["pdf"], natural_ink=True,
                             care_level=50, mood_map="missing")


def test_scale_command_generates_comparison_without_overwriting(tmp_path, capsys):
    import json
    import xml.etree.ElementTree as ET

    pytest.importorskip("matplotlib")
    pytest.importorskip("PIL")
    pytest.importorskip("fontTools")
    from PIL import Image
    from vanguard.cli import main

    ns = "http://www.w3.org/2000/svg"
    root = ET.Element(f"{{{ns}}}svg", {"data-style": json.dumps(
        {"width": 1, "space": 1, "slopes": [0], "breaks": .2})})
    symbol = ET.SubElement(root, f"{{{ns}}}symbol", {"data-text": "а"})
    ET.SubElement(symbol, f"{{{ns}}}path", {"d": "M4 50 L30 50 L30 75 L4 75 Z"})
    bank = tmp_path / "bank.svg"
    ET.ElementTree(root).write(bank, encoding="utf-8")
    output = tmp_path / "scale"
    args = ["document", "ink-care-scale", "--text", "ааа", "--glyphs", str(bank),
            "--style", str(bank), "--output", str(output), "--dpi", "72"]
    assert main(args) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["levels"] == [0, 25, 50, 75, 100]
    with Image.open(output.with_suffix(".png")) as image:
        assert image.width > 100 and image.height > 100
    assert output.with_suffix(".pdf").read_bytes().startswith(b"%PDF")
    original = output.with_suffix(".png").read_bytes()
    assert main(args) != 0
    assert output.with_suffix(".png").read_bytes() == original
