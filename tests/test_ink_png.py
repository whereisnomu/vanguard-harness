import json

import pytest

from vanguard.cli import main


def test_handwriting_exports_page_images(tmp_path):
    image = pytest.importorskip("PIL.Image")
    pytest.importorskip("matplotlib")
    pytest.importorskip("fontTools")
    bank = tmp_path / "bank.svg"
    bank.write_text('<svg xmlns="http://www.w3.org/2000/svg"><symbol data-text="а" '
                    'data-advance="40"><path d="M4 40 L32 40 L32 75 L4 75 Z"/></symbol></svg>',
                    encoding="utf-8")
    document = tmp_path / "document.json"
    document.write_text(json.dumps({"title": "а", "blocks": [{"text": "а"}]}), encoding="utf-8")
    output = tmp_path / "page"
    assert main(["document", "handwriting", str(document), "--glyphs", str(bank),
                 "--output", str(output), "--format", "png", "--dpi", "72"]) == 0
    with image.open(output.with_suffix(".png")) as page:
        assert page.size == (595, 842)
        assert page.mode == "RGB"
        assert page.getpixel((0, 0)) == (255, 255, 255)
        assert len(page.getcolors(1000000)) > 1
