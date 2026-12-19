import json
import xml.etree.ElementTree as ET

import pytest

from vanguard.cli import main

pytest.importorskip("fontTools")


def test_contextual_handwriting_exports_repeatable_connected_svg(tmp_path):
    ns = "http://www.w3.org/2000/svg"
    root = ET.Element(f"{{{ns}}}svg", {
        "data-style": json.dumps({"width": 1, "space": 1, "slopes": [0],
                                  "breaks": .1, "pairs": {"аб": 1, "ба": 1}})
    })
    for letter in "аб":
        symbol = ET.SubElement(root, f"{{{ns}}}symbol",
                               {"data-text": letter, "data-advance": "40"})
        ET.SubElement(symbol, f"{{{ns}}}path", {"d": "M10 35 L12 35 L12 37 L10 37 Z"})
        ET.SubElement(symbol, f"{{{ns}}}path", {"d": "M1 60 L36 60 L36 62 L1 62 Z"})
    bank = tmp_path / "bank.svg"
    ET.ElementTree(root).write(bank, encoding="utf-8")
    document = tmp_path / "document.json"
    document.write_text(json.dumps({"title": "абаба", "blocks": [{"text": "абаба"}]}),
                        encoding="utf-8")
    for name in ("first", "second"):
        assert main(["document", "handwriting", str(document), "--glyphs", str(bank),
                     "--style", str(bank), "--output", str(tmp_path / name),
                     "--format", "svg", "--seed", "19", "--size", "28"]) == 0
    first = (tmp_path / "first.svg").read_text(encoding="utf-8")
    assert first == (tmp_path / "second.svg").read_text(encoding="utf-8")
    assert 'd="M0 ' in first and " C" in first
