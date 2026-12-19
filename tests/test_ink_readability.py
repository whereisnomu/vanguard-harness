from vanguard.handwriting import layout

def _bank():
    shape = ["M4 42 L36 42 L36 75 L4 75 Z"]
    return {**{c: [(shape, 50, 75)] for c in "равн"}, "равна": [(shape, 150, 75)]}

def test_layout_avoids_compressed_whole_words(monkeypatch):
    from vanguard import ink_selection

    seen = []
    def select(keys, bank, style, recent, rng):
        seen.extend(keys)
        return [bank[key][0] for key in keys]
    monkeypatch.setattr(ink_selection, "select_forms", select)
    style = {"width": 1, "space": 1, "slopes": [0], "breaks": .2}
    layout({"title": "равна", "blocks": []}, _bank(), size=24, style=style)
    assert seen == list("равна")

def test_layout_keeps_readable_observed_words(monkeypatch):
    from vanguard import ink_selection

    seen = []
    def select(keys, bank, style, recent, rng):
        seen.extend(keys)
        return [bank[key][0] for key in keys]
    monkeypatch.setattr(ink_selection, "select_forms", select)
    bank = _bank()
    bank["равна"] = [(bank["а"][0][0], 250, 75)]
    style = {"width": 1, "space": 1, "slopes": [0], "breaks": .2}
    layout({"title": "равна", "blocks": []}, bank, size=24, style=style)
    assert seen == ["равна"]


def test_synthetic_az_is_shaped_in_context(monkeypatch):
    from vanguard import ink_selection

    seen = []
    def select(keys, bank, style, recent, rng):
        seen.extend(keys)
        return [bank[key][0] for key in keys]
    monkeypatch.setattr(ink_selection, "select_forms", select)
    shape = ["M4 42 L36 42 L36 75 L4 75 Z"]
    bank = {**{c: [(shape, 50, 75)] for c in "газа"}, "аз": [(shape, 95, 75)]}
    style = {"width": 1, "space": 1, "slopes": [0], "breaks": .2,
             "synthetic_pairs": {"аз"}}
    layout({"title": "газа", "blocks": []}, bank, size=24, style=style)
    assert seen == list("газа")


def test_az_spacing_brings_entry_and_exit_together():
    from vanguard.ink_spacing import position_offsets

    contacts = [(None, (10, 0, 0)), ((17, 3, 0), None)]
    ordinary = position_offsets(contacts, [True], 24, ["на"])
    adjusted = position_offsets(contacts, [True], 24, ["аз"])
    def distance(offsets):
        return abs(7 + offsets[1][0] - offsets[0][0]) + abs(3 + offsets[1][1] - offsets[0][1])
    assert distance(adjusted) < distance(ordinary)


def test_cli_exposes_careful_joins(monkeypatch, tmp_path):
    from vanguard import handwriting
    from vanguard.cli import main

    calls = []
    def generate(*args, **kwargs):
        calls.append(kwargs)
        return []
    monkeypatch.setattr(handwriting, "generate_handwriting", generate)
    args = ["document", "handwriting", "input.json", "--glyphs", "bank.svg",
            "--style", "style.svg", "--output", str(tmp_path / "out"), "--careful-joins"]
    assert main(args) == 0
    assert calls == [{"careful_joins": True}]


def test_careful_joins_enable_geometry_without_mutating_profile(monkeypatch, tmp_path):
    import json
    from vanguard import handwriting

    bank = tmp_path / "bank.svg"
    bank.write_text('<svg xmlns="http://www.w3.org/2000/svg"><symbol data-text="а">'
                    '<path d="M4 42 L36 42 L36 75 L4 75 Z"/></symbol></svg>', encoding="utf-8")
    profile = tmp_path / "style.svg"
    profile.write_text('<svg xmlns="http://www.w3.org/2000/svg" '
                       'data-style=\'{"width":1,"space":1,"slopes":[0],"breaks":0.2}\'>'
                       '<symbol data-text="а"><path d="M4 42 L36 42 L36 75 L4 75 Z"/></symbol></svg>',
                       encoding="utf-8")
    doc = tmp_path / "document.json"
    doc.write_text(json.dumps({"title": "а", "blocks": [{"text": "а"}]}), encoding="utf-8")
    styles = []
    def capture(doc, bank, seed, size, text_bank, style, pace_variation):
        styles.append(style)
        return [[]]
    monkeypatch.setattr(handwriting, "layout", capture)
    handwriting.generate_handwriting(doc, bank, tmp_path / "careful", ["svg"],
                                     style=profile, careful_joins=True)
    handwriting.generate_handwriting(doc, bank, tmp_path / "normal", ["svg"], style=profile)
    assert styles[0]["forward_contacts"] and styles[0]["bridge_guard"]
    assert not styles[1]["forward_contacts"] and not styles[1]["bridge_guard"]
    import pytest
    with pytest.raises(ValueError, match="requires --style"):
        handwriting.generate_handwriting(doc, bank, tmp_path / "invalid", ["svg"], careful_joins=True)
