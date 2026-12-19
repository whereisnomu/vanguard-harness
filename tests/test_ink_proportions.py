import json
import xml.etree.ElementTree as ET

import pytest


def test_word_correction_is_bounded_and_preserves_vertical_geometry():
    pytest.importorskip("fontTools")
    from vanguard.ink_proportions import correct_word

    items = [(["M0 50 L40 50 L40 70 L0 70 Z"], (1, 0, 0, 1, 0, -70), 40, 0, "а"),
             (["M0 50 L40 50 L40 70 L0 70 Z"], (1, 0, 0, 1, 0, -70), 40, 1, "б")]
    corrected = correct_word(items, "аба", 20, {"а": .3, "б": .3})
    assert corrected[0][1][0] == pytest.approx(.8725)
    assert corrected[0][1][3] == 1
    assert corrected[1][2] == pytest.approx(40*.8725)
    assert corrected[1][3] == 1
    assert items[0][2] == 40
    assert correct_word(items, "аб", 20, {"а": .3}) == items
    assert correct_word(items, "абв", 20, {}) == items


def test_legacy_style_and_unsafe_widths_are_ignored(tmp_path):
    from vanguard.ink_style import read_style
    from vanguard.ink_proportions import correct_word

    root = ET.Element("svg")
    root.set("data-style", json.dumps(dict(width=1, space=1, slopes=[0], breaks=.2)))
    path = tmp_path / "style.svg"
    ET.ElementTree(root).write(path, encoding="utf-8")
    assert not read_style(path)["letter_widths"]
    items = [(["M0 0 L10 0 L10 10 Z"], (1, 0, 0, 1, 0, 0), 10, 0, "а")]
    assert correct_word(items, "ааа", 20, {"а": float("nan")}) == items
