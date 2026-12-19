import gzip
import xml.etree.ElementTree as ET

import pytest

from vanguard.cli import main


def test_synthetic_bank_is_reproducible_and_combines_after_style(tmp_path):
    pytest.importorskip("fontTools")
    from vanguard.handwriting import load_glyphs, load_ink_bank
    from vanguard.ink_augment import augment

    source = tmp_path / "source.svg"
    source.write_text('<svg xmlns="http://www.w3.org/2000/svg"><defs>'
                      '<symbol data-text="а" data-advance="40"><path d="M4 45 L25 40 L32 75 L4 75 Z"/></symbol>'
                      '<symbol data-text="аб" data-advance="70"><path d="M4 40 L65 45 L65 75 L4 75 Z"/></symbol>'
                      '<symbol data-text="а аб" data-phrase="true" data-advance="120">'
                      '<path d="M4 40 L115 45 L115 75 L4 75 Z"/></symbol></defs></svg>',
                      encoding="utf-8")
    first, second = tmp_path / "one.svgz", tmp_path / "two.svgz"
    assert main(["document", "ink-augment", str(source), "--output", str(first),
                 "--variants", "2", "--seed", "42"]) == 0
    augment(source, second, variants=2, seed=42)
    assert first.read_bytes() == second.read_bytes()
    with gzip.open(first, "rb") as stream:
        root = ET.fromstring(stream.read())
    assert root.get("data-origin") == "synthetic"
    assert root.get("data-source-sha256")
    generated = load_glyphs(first)
    assert set(generated) == {"а", "аб", "а аб"}
    assert len(generated["а"]) == 2
    assert generated["а"][0][0] != generated["а"][1][0]
    combined = load_ink_bank(source, source, [first])
    assert len(combined["а"]) == 3
    assert combined["а"][0] == load_glyphs(source)["а"][0]
    with pytest.raises(FileExistsError):
        augment(source, first)


def test_compressed_bank_has_expansion_limit(tmp_path, monkeypatch):
    from vanguard import handwriting

    path = tmp_path / "large.svgz"
    with gzip.open(path, "wb") as stream:
        stream.write(b"x" * 100)
    monkeypatch.setattr(handwriting, "MAX_SVGZ_EXPANDED_BYTES", 50)
    with pytest.raises(ValueError, match="decompressed"):
        handwriting.load_glyphs(path)

def test_generated_pairs_fill_only_missing_groups(tmp_path):
    pytest.importorskip("fontTools")
    from vanguard.handwriting import load_glyphs
    from vanguard.ink_pairs import add_pairs

    source = tmp_path / "source.svg"
    source.write_text('<svg xmlns="http://www.w3.org/2000/svg"><defs>'
                      '<symbol data-text="а" data-advance="40"><path d="M4 40 L32 40 L32 75 L4 75 Z"/></symbol>'
                      '<symbol data-text="б" data-advance="40"><path d="M4 40 L32 40 L32 75 L4 75 Z"/></symbol>'
                      '</defs></svg>', encoding="utf-8")
    output = tmp_path / "pairs.svgz"
    assert main(["document", "ink-pairs", str(source), "--output", str(output),
                 "--seed", "4"]) == 0
    pairs = load_glyphs(output)
    assert set(pairs) == {"аа", "аб", "ба", "бб"}
    bank = load_glyphs(source)
    bank["аб"] = [(["observed"], 70, 75)]
    assert add_pairs(bank, [output]) == {"аа", "ба", "бб"}
    assert bank["аб"][0][0] == ["observed"]

def test_document_phrases_can_be_generated_and_used(tmp_path, monkeypatch):
    import json
    from vanguard.handwriting import load_glyphs

    pytest.importorskip("fontTools")
    source = tmp_path / "style.svg"
    style = '{"width":1,"space":1,"slopes":[0],"breaks":0.3,"pairs":{}}'
    source.write_text('<svg xmlns="http://www.w3.org/2000/svg" data-style=\''+style+'\'><defs>'
                      '<symbol data-text="а" data-advance="40"><path d="M4 40 L32 40 L32 75 L4 75 Z"/></symbol>'
                      '<symbol data-text="б" data-advance="40"><path d="M4 40 L32 40 L32 75 L4 75 Z"/></symbol>'
                      '</defs></svg>', encoding="utf-8")
    document = tmp_path / "doc.json"
    document.write_text(json.dumps({"title": "а б", "blocks": [{"text": "а"}]}), encoding="utf-8")
    output = tmp_path / "phrases.svgz"
    assert main(["document", "ink-phrases", str(source), "--document", str(document),
                 "--output", str(output), "--variants", "2", "--seed", "5"]) == 0
    phrases = load_glyphs(output)
    assert len(phrases["а б"]) == 2
    assert phrases["а б"][0][0] != phrases["а б"][1][0]
    from vanguard import handwriting
    from vanguard.ink_style import read_style

    bank = handwriting.load_ink_bank(source, source, [output])
    seen = []
    original = handwriting._warp_path

    def record(path, advance, variant):
        seen.append(path)
        return original(path, advance, variant)

    monkeypatch.setattr(handwriting, "_warp_path", record)
    handwriting.layout({"title": "а б", "blocks": []}, bank, style=read_style(source))
    assert any(option[0][0] in seen for option in phrases["а б"])
    assert main(["document", "handwriting", str(document), "--glyphs", str(source),
                 "--style", str(source), "--extra-glyphs", str(output),
                 "--output", str(tmp_path / "render"), "--format", "svg"]) == 0

def test_pair_bank_is_used_by_the_renderer(tmp_path, monkeypatch):
    pytest.importorskip("fontTools")
    from vanguard import handwriting
    from vanguard.ink_pairs import add_pairs

    source = tmp_path / "source.svg"
    source.write_text('<svg xmlns="http://www.w3.org/2000/svg"><defs>'
                      '<symbol data-text="а" data-advance="40"><path d="M4 40 L32 40 L32 75 L4 75 Z"/></symbol>'
                      '<symbol data-text="б" data-advance="40"><path d="M4 40 L32 40 L32 75 L4 75 Z"/></symbol>'
                      '</defs></svg>', encoding="utf-8")
    path = tmp_path / "pairs.svgz"
    assert main(["document", "ink-pairs", str(source), "--output", str(path)]) == 0
    bank = handwriting.load_glyphs(source)
    add_pairs(bank, [path])
    seen = []
    original = handwriting._warp_path

    def record(d, advance, variant):
        seen.append(d)
        return original(d, advance, variant)

    monkeypatch.setattr(handwriting, "_warp_path", record)
    handwriting.layout({"title": "аб", "blocks": []}, bank)
    assert bank["аб"][0][0][0] in seen
