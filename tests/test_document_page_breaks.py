import json

import pytest

from vanguard.documents import parse_document, render_source


def _document(tmp_path, blocks):
    path = tmp_path / "document.json"
    path.write_text(json.dumps({"title": "a", "blocks": blocks}), encoding="utf-8")
    return path


def test_page_break_is_valid_and_exported(tmp_path):
    doc = parse_document(_document(tmp_path, [{"text": "a"}, {"page_break": True}, {"text": "a"}]))
    assert r"\newpage" in render_source(doc, "tex")
    assert "page-break-after" in render_source(doc, "md")


@pytest.mark.parametrize("blocks", [
    [{"page_break": False}, {"text": "a"}],
    [{"page_break": 1}, {"text": "a"}],
    [{"text": "a"}, {"page_break": True}],
    [{"page_break": True}, {"page_break": True}, {"text": "a"}],
])
def test_invalid_or_redundant_breaks_are_rejected(tmp_path, blocks):
    with pytest.raises(ValueError, match="page.break"):
        parse_document(_document(tmp_path, blocks))


def test_handwritten_break_and_coverage(tmp_path):
    pytest.importorskip("fontTools")
    from vanguard.handwriting import coverage, layout

    doc = parse_document(_document(tmp_path, [{"text": "a"}, {"page_break": True}, {"text": "a"}]))
    bank = {"a": [(["M4 42 L36 42 L36 75 L4 75 Z"], 50, 75)]}
    assert coverage(doc, bank)["missing_text"] == []
    pages = layout(doc, bank, seed=3)
    assert len(pages) == 2
    assert all(pages)


def test_leading_break_can_make_a_title_page(tmp_path):
    pytest.importorskip("fontTools")
    from vanguard.handwriting import layout

    doc = parse_document(_document(tmp_path, [{"page_break": True}, {"text": "a"}]))
    bank = {"a": [(["M4 42 L36 42 L36 75 L4 75 Z"], 50, 75)]}
    assert len(layout(doc, bank, seed=3)) == 2


def test_docx_pipeline_uses_openxml_page_break(tmp_path, monkeypatch):
    from vanguard import documents

    source = _document(tmp_path, [{"text": "a"}, {"page_break": True}, {"text": "a"}])
    captured = []
    def pandoc(name, args, cwd):
        assert name == "pandoc"
        captured.append((cwd / "document-word.md").read_text(encoding="utf-8"))
        (cwd / "document.docx").write_bytes(b"test")
    monkeypatch.setattr(documents, "_tool", pandoc)
    documents.generate_document(source, tmp_path / "output", ["docx"])
    assert "{=openxml}" in captured[0]
    assert 'w:type="page"' in captured[0]
    assert "page-break-after" not in captured[0]


def test_pandoc_docx_contains_page_break_when_available(tmp_path):
    import shutil
    import zipfile
    from vanguard.documents import generate_document

    if not shutil.which("pandoc"):
        pytest.skip("pandoc is not installed")
    source = _document(tmp_path, [{"text": "a"}, {"page_break": True}, {"text": "a"}])
    generate_document(source, tmp_path / "output", ["docx"])
    with zipfile.ZipFile(tmp_path / "output.docx") as archive:
        xml = archive.read("word/document.xml")
    assert b'w:type="page"' in xml


def test_documented_page_break_example_valid():
    from pathlib import Path
    from vanguard.documents import parse_document

    root = Path(__file__).resolve().parents[1]
    doc = parse_document(root / "examples/document-generation/page-breaks.json")
    assert {"page_break": True} in doc["blocks"]
