import json
import xml.etree.ElementTree as ET

import pytest

from vanguard.cli import main


def test_observed_phrase_is_used_with_punctuation(tmp_path, monkeypatch):
    image = pytest.importorskip("PIL.Image")
    draw = pytest.importorskip("PIL.ImageDraw")
    pytest.importorskip("fontTools")
    from vanguard import handwriting
    from vanguard.ink_style import read_style

    sheet = image.new("L", (290, 65), 255)
    pen = draw.Draw(sheet)
    words = []
    for x in (10, 145):
        for i in range(6):
            left = x + i*16
            pen.line((left+3, 17, left+5, 37), fill=0, width=3)
            pen.line((left+5, 37, left+16, 34), fill=0, width=2)
        words.append(["абабаб", x, 12, x+100, 43, 38])
    sheet.save(tmp_path / "scan.png")
    mapping = tmp_path / "map.json"
    mapping.write_text(json.dumps({"lines": [{"image": "scan.png", "unit": 20,
                                              "words": words}]}), encoding="utf-8")
    output = tmp_path / "style.svg"
    assert main(["document", "ink-style", str(mapping), "--output", str(output),
                 "--phrases"]) == 0
    symbols = ET.parse(output).iter("{http://www.w3.org/2000/svg}symbol")
    assert any(s.get("data-phrase") == "true" for s in symbols)
    bank = handwriting.load_glyphs(output)
    phrase = "абабаб абабаб"
    assert phrase in bank
    bank["."] = [(["M1 70 L2 70 L2 71 Z"], 5, 75)]
    original = handwriting._warp_path
    seen = []

    def record(path, advance, variant):
        seen.append(path)
        return original(path, advance, variant)

    monkeypatch.setattr(handwriting, "_warp_path", record)
    handwriting.layout({"title": phrase+".", "blocks": []}, bank, seed=4,
                       style=read_style(output))
    assert bank[phrase][0][0][0] in seen
    assert bank["."][0][0][0] in seen


def test_phrase_symbols_require_explicit_valid_marker(tmp_path):
    ns = "http://www.w3.org/2000/svg"
    from vanguard.handwriting import load_glyphs

    path = tmp_path / "invalid.svg"
    path.write_text(f'<svg xmlns="{ns}"><symbol data-text="а  б" data-phrase="true" '
                    'data-advance="70"><path d="M1 1 L2 2 Z"/></symbol></svg>', encoding="utf-8")
    with pytest.raises(ValueError, match="invalid phrase"):
        load_glyphs(path)

def test_phrase_retains_height_and_descent_of_sloping_words(tmp_path):
    image = pytest.importorskip("PIL.Image")
    draw = pytest.importorskip("PIL.ImageDraw")
    from vanguard.ink_phrases import phrase_samples
    from vanguard.glyphs import build_bank
    from vanguard.handwriting import load_glyphs

    scan = image.new("L", (150, 80), 255)
    pen = draw.Draw(scan)
    pen.line((7, 10, 25, 50, 60, 12), fill=0, width=4)
    pen.line((78, 20, 98, 60, 130, 22), fill=0, width=4)
    row = {"unit": 20, "words": [["слово", 5, 8, 65, 53, 45],
                                  ["рядом", 75, 18, 135, 63, 55]]}
    phrases = phrase_samples(scan, row, tmp_path, 0)
    assert len(phrases) == 1
    assert phrases[0]["height"] > 70
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"glyphs": phrases}), encoding="utf-8")
    bank = tmp_path / "bank.svg"
    build_bank(manifest, bank)
    assert "слово рядом" in load_glyphs(bank)
