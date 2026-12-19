import json
import xml.etree.ElementTree as ET

import pytest

from vanguard.cli import main


def test_annotated_style_can_export_connected_groups(tmp_path):
    image = pytest.importorskip("PIL.Image")
    draw = pytest.importorskip("PIL.ImageDraw")
    sheet = image.new("L", (310, 65), 255)
    pen = draw.Draw(sheet)
    words = []
    for x in (10, 160):
        # A synthetic connected six-letter sample with narrow joining strokes.
        for i in range(6):
            left = x + i*16
            pen.line((left+3, 17, left+5, 37), fill=0, width=3)
            pen.line((left+5, 37, left+16, 34), fill=0, width=2)
        words.append(["абабаб", x, 12, x+100, 43, 38])
    pen.line((10, 52, 250, 52), fill=0, width=2)
    sheet.save(tmp_path / "scan.png")
    mapping = tmp_path / "map.json"
    mapping.write_text(json.dumps({"lines": [{"image": "scan.png", "unit": 20,
                                              "words": words}],
                                   "strokes": [{"image": "scan.png", "start": [10, 52],
                                                "end": [250, 52], "radius": 4}]}), encoding="utf-8")
    output = tmp_path / "style.svg"
    assert main(["document", "ink-style", str(mapping), "--output", str(output), "--fragments"]) == 0
    stats = json.loads(ET.parse(output).getroot().attrib["data-style"])
    assert stats["fragments"] > 0
    assert len(stats["pen_lines"]) == 1
    assert len(stats["pen_lines"][0]["offsets"]) == 17
    assert len(stats["pen_lines"][0]["detail"]["offsets"]) == 65
    assert any(len(s.attrib["data-text"]) in (2, 3)
               for s in ET.parse(output).iter("{http://www.w3.org/2000/svg}symbol"))
    thinner = tmp_path / "thinner.svg"
    assert main(["document", "ink-style", str(mapping), "--output", str(thinner),
                 "--fragments", "--thin", "1"]) == 0
    assert ET.parse(thinner).getroot().attrib["data-style"]


def test_plot_exports_seeded_ink_and_rejects_parallel_lines(tmp_path):
    pytest.importorskip("fontTools")
    pytest.importorskip("matplotlib")
    ns = "http://www.w3.org/2000/svg"
    root = ET.Element(f"{{{ns}}}svg")
    symbol = ET.SubElement(root, f"{{{ns}}}symbol", {"data-text": "а", "data-advance": "40"})
    ET.SubElement(symbol, f"{{{ns}}}path", {"d": "M1 60 L36 60 L36 62 L1 62 Z"})
    bank = tmp_path / "bank.svg"
    ET.ElementTree(root).write(bank, encoding="utf-8")
    document = tmp_path / "doc.json"
    document.write_text(json.dumps({"title": "а", "blocks": [{"text": "а"}]}), encoding="utf-8")
    base = ["document", "handwriting", str(document), "--glyphs", str(bank), "--format", "svg"]
    for name in ("one", "two"):
        assert main(base + ["--output", str(tmp_path / name), "--plot", "-1", "7", "1", "-3",
                            "--seed", "19"]) == 0
    graph = (tmp_path / "one-002.svg").read_text(encoding="utf-8")
    assert graph == (tmp_path / "two-002.svg").read_text(encoding="utf-8")
    assert graph.count(" C") > 10
    assert main(base + ["--output", str(tmp_path / "parallel"), "--plot", "1", "2", "1", "3"]) != 0
    assert not list(tmp_path.glob("parallel*"))

def test_sampled_pen_profile_tracks_density(tmp_path):
    image = pytest.importorskip("PIL.Image")
    from vanguard.ink_profile import sample_lines

    scan = image.new("L", (200, 30), 255)
    for x in range(10, 190):
        shade = 20 + round(100*x/200)
        for y in range(14, 17):
            scan.putpixel((x, y), shade)
    scan.save(tmp_path / "line.png")
    profile = sample_lines([{"image": "line.png", "start": [10, 15],
                             "end": [189, 15], "radius": 4}], tmp_path)[0]
    assert len(profile["tones"]) == 17
    assert profile["tones"][0] > profile["tones"][-1]
    assert all(.75 <= value <= 1.25 for value in profile["tones"])
    detail = profile["detail"]
    assert len(detail["offsets"]) == len(detail["widths"]) == len(detail["tones"]) == 65
    assert detail["offsets"][0] == detail["offsets"][-1] == 0
    assert detail["tones"][0] > detail["tones"][-1]
