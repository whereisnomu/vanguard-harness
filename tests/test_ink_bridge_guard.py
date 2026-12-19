import json
import random
import xml.etree.ElementTree as ET

from vanguard.handwriting import layout
from vanguard.ink_geometry import bridge_blocked, intersects_ink
from vanguard.ink_style import edges, join, read_style, stroke_contact


def test_forward_contact_uses_rightward_branch():
    # A closed shape whose leftmost point belongs to a leftward closing edge.
    path = "M14 68 L30 58 L46 68 L14 68 Z"
    backward = edges(path)
    forward = edges(path, True)
    assert backward[0][2] < 0
    assert backward[0][0] == 14
    assert forward[0][2] > 0 and forward[1][2] > 0
    assert forward[0][0] == 30
    # Without the opt-in flag the historical contact is unchanged.
    assert stroke_contact([path], (1, 0, 0, 1, 0, 0), 0) == stroke_contact(
        [path], (1, 0, 0, 1, 0, 0), 0, False)


def test_bridge_blocked_detects_ink_and_closed_counters():
    rect = ["M0 55 L20 55 L20 75 L0 75 Z"]
    obstacle = ["M30 45 L35 45 L35 55 L30 55 Z"]
    key = ((rect, (1, 0, 0, 1, 0, 0)),)
    assert not bridge_blocked((20, 65, 0), (45, 65, 0), key)
    assert bridge_blocked((20, 50, 0), (45, 50, 0), ((obstacle, (1, 0, 0, 1, 0, 0)),))
    # A counter enclosed by an outer contour still counts as blocked.
    ring = ["M0 40 L40 40 L40 80 L0 80 Z", "M10 45 L30 45 L30 75 L10 75 Z"]
    assert intersects_ink((20, 60), ring, (1, 0, 0, 1, 0, 0))


def test_join_accepts_optional_blocking_predicate():
    rng = random.Random(1)
    assert join((0, 0, 0), (4, 0, 0), 20, rng) is not None
    assert join((0, 0, 0), (4, 0, 0), 20, rng, blocked=lambda a, b: True) is None
    assert join((0, 0, 0), (4, 0, 0), 20, rng, blocked=lambda a, b: False) is not None


def _bank(tmp_path):
    ns = "http://www.w3.org/2000/svg"
    root = ET.Element(f"{{{ns}}}svg")
    for letter, x in (("а", 0), ("б", 30)):
        symbol = ET.SubElement(root, f"{{{ns}}}symbol", {"data-text": letter, "data-advance": "40"})
        ET.SubElement(symbol, f"{{{ns}}}path",
                      {"d": f"M{x+4} 58 L{x+36} 58 L{x+36} 61 L{x+4} 61 Z"})
    bank = tmp_path / "bank.svg"
    ET.ElementTree(root).write(bank, encoding="utf-8")
    return bank


def test_style_flags_are_optional_and_read_from_metadata(tmp_path):
    stats = {"width": 1, "space": 1, "slopes": [0], "breaks": .2, "pairs": {}}
    ns = "http://www.w3.org/2000/svg"
    root = ET.Element(f"{{{ns}}}svg", {"data-style": json.dumps(stats)})
    plain = tmp_path / "plain.svg"
    ET.ElementTree(root).write(plain, encoding="utf-8")
    style = read_style(plain)
    assert style["forward_contacts"] is False and style["bridge_guard"] is False
    stats.update(forward_contacts=True, bridge_guard=True)
    root.set("data-style", json.dumps(stats))
    guarded = tmp_path / "guarded.svg"
    ET.ElementTree(root).write(guarded, encoding="utf-8")
    style = read_style(guarded)
    assert style["forward_contacts"] is True and style["bridge_guard"] is True


def test_layout_flags_are_reproducible_and_do_not_change_default(tmp_path):
    bank_path = _bank(tmp_path)
    from vanguard.handwriting import load_glyphs

    bank = load_glyphs(bank_path)
    doc = {"title": "аба", "blocks": [{"text": "абаба"}]}
    base = {"width": 1, "space": 1, "slopes": [0], "breaks": .1, "pairs": {"аб": 1, "ба": 1}}
    plain = layout(doc, bank, seed=7, size=24, style=base)
    guarded_style = {**base, "forward_contacts": True, "bridge_guard": True}
    first = layout(doc, bank, seed=7, size=24, style=guarded_style)
    second = layout(doc, bank, seed=7, size=24, style=guarded_style)
    assert first == second
    # Default behaviour with flags off matches a style dict without the keys.
    assert plain == layout(doc, bank, seed=7, size=24,
                           style={**base, "forward_contacts": False, "bridge_guard": False})
    assert first
