import gzip
import json
import random
import xml.etree.ElementTree as ET

import pytest

from vanguard.handwriting import load_glyphs
from vanguard.ink_connections import ConnectionModel, boundary_observations
from vanguard.ink_reference import add_references, build_reference
from vanguard.ink_selection import select_forms
from vanguard.ink_style import join


def test_connection_counts_shrink_rare_pairs_and_keep_legacy_profiles():
    model = ConnectionModel({"pair_counts": {"ра": [12, 12], "ро": [0, 1], "ма": [2, 4]}})
    assert 0 < model.probability("ро") < 1
    assert model.probability("ра") > model.probability("ро")
    assert 0 < model.probability("яя") < 1
    assert ConnectionModel({"pairs": {"ра": .8}}).probability("ра") == pytest.approx(.8)
    assert ConnectionModel({"breaks": .2}).probability("аб") == pytest.approx(.8)
    assert boundary_observations("абв", [1]*30) == [("аб", True), ("бв", True)]
    assert boundary_observations("аб", [1]*20) == []


def test_bridges_reject_incompatible_contacts():
    rng = random.Random(1)
    assert join((0, 0, 0), (4, 1, 0), 20, rng)
    assert join((0, 0, 0), (6, 0, 0), 20, rng) is None
    assert join((0, 0, 0), (4, 5, 0), 20, rng) is None
    assert join((0, 0, -.9), (4, 0, .9), 20, rng) is None
    assert join(None, (4, 0, 0), 20, rng) is None


def test_licensed_reference_is_fitted_and_kept_secondary(tmp_path):
    pytest.importorskip("matplotlib")
    pytest.importorskip("fontTools")
    from fontTools.fontBuilder import FontBuilder
    from fontTools.pens.ttGlyphPen import TTGlyphPen

    pen = TTGlyphPen(None)
    pen.moveTo((0, 0))
    pen.lineTo((600, 0))
    pen.lineTo((600, 500))
    pen.lineTo((0, 500))
    pen.closePath()
    glyph = pen.glyph()
    empty = TTGlyphPen(None).glyph()
    font = FontBuilder(1000, isTTF=True)
    font.setupGlyphOrder([".notdef", "uni0430"])
    font.setupCharacterMap({ord("а"): "uni0430"})
    font.setupGlyf({".notdef": empty, "uni0430": glyph})
    font.setupHorizontalMetrics({".notdef": (600, 0), "uni0430": (600, 0)})
    font.setupHorizontalHeader(ascent=800, descent=-200)
    font.setupNameTable({"familyName": "Test", "styleName": "Regular"})
    font.setupOS2(sTypoAscender=800, sTypoDescender=-200, usWinAscent=800, usWinDescent=200)
    font.setupPost()
    font.setupMaxp()
    font.save(tmp_path / "test.ttf")
    (tmp_path / "OFL.txt").write_text("Copyright Test\nSIL OPEN FONT LICENSE", encoding="utf-8")
    manifest = tmp_path / "fonts.json"
    manifest.write_text(json.dumps({"fonts": [{"font": "test.ttf", "license": "OFL.txt",
                                                "url": "https://example.org/font"}]}), encoding="utf-8")
    source = tmp_path / "source.svg"
    source.write_text('<svg xmlns="http://www.w3.org/2000/svg"><symbol data-text="а" data-advance="40">'
                      '<path d="M5 50 L35 50 L35 75 L5 75 Z"/></symbol></svg>', encoding="utf-8")
    out = tmp_path / "reference.svgz"
    result = build_reference(source, manifest, out, max_distance=12)
    assert result["letters"] == 1
    with gzip.open(out) as stream:
        root = ET.fromstring(stream.read())
    metadata = json.loads(root.find("{http://www.w3.org/2000/svg}metadata").text)
    assert metadata["sources"][0]["sha256"]
    assert "SIL OPEN FONT LICENSE" in metadata["sources"][0]["license"]
    bank = load_glyphs(source)
    starts = add_references(bank, [out])
    assert starts == {"а": 1}
    style = {"breaks": .2, "pairs": {}, "reference_starts": starts}
    choices = [select_forms(["а"], bank, style, {}, random.Random(i))[0] for i in range(300)]
    assert choices.count(bank["а"][0]) > 250
    with pytest.raises(FileExistsError):
        build_reference(source, manifest, out)
    (tmp_path / "OFL.txt").write_text("unlicensed", encoding="utf-8")
    with pytest.raises(ValueError, match="License"):
        build_reference(source, manifest, tmp_path / "bad.svgz")


def test_reference_bank_rejects_nonletters(tmp_path):
    source = tmp_path / "reference.svg"
    source.write_text('<svg xmlns="http://www.w3.org/2000/svg"><symbol data-text="аб">'
                      '<path d="M1 50 L5 50 L5 75 Z"/></symbol></svg>', encoding="utf-8")
    with pytest.raises(ValueError, match="Cyrillic"):
        add_references({}, [source])

def test_pair_bank_can_preserve_pen_lifts(tmp_path):
    pytest.importorskip("fontTools")
    from vanguard.ink_pairs import make_pairs

    source = tmp_path / "style.svg"
    style = json.dumps({"width": 1, "space": 1, "slopes": [0], "breaks": .3,
                        "pair_counts": {"аа": [0, 20], "аб": [0, 20], "ба": [0, 20], "бб": [0, 20]}})
    source.write_text('<svg xmlns="http://www.w3.org/2000/svg" data-style=\''+style+'\'>'
                      '<symbol data-text="а" data-advance="40"><path d="M4 55 L32 55 L32 75 L4 75 Z"/></symbol>'
                      '<symbol data-text="б" data-advance="40"><path d="M4 55 L32 55 L32 75 L4 75 Z"/></symbol>'
                      '</svg>', encoding="utf-8")
    first, second = tmp_path / "first.svgz", tmp_path / "second.svgz"
    report = make_pairs(source, first, seed=5)
    make_pairs(source, second, seed=5)
    assert report["joined"] == 0
    assert report["separate"] == report["pairs"] == 4
    assert first.read_bytes() == second.read_bytes()
    with gzip.open(first) as stream:
        root = ET.fromstring(stream.read())
    assert all(symbol.get("data-connection") == "separate"
               for symbol in root.iter("{http://www.w3.org/2000/svg}symbol"))
