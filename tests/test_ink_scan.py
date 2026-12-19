import pytest


def test_scan_texture_is_seeded_and_preserves_dark_ink():
    np = pytest.importorskip("numpy")
    image = pytest.importorskip("PIL.Image")
    from vanguard.ink_scan import scan_texture

    source = image.new("RGB", (240, 180), "white")
    for x in range(20, 220):
        source.putpixel((x, 80), (22, 40, 88))
        source.putpixel((x, 81), (22, 40, 88))
    a = scan_texture(source, 41)
    assert np.array_equal(np.asarray(a), np.asarray(scan_texture(source, 41)))
    assert not np.array_equal(np.asarray(a), np.asarray(scan_texture(source, 42)))
    assert np.asarray(a)[80:82, 30:210].mean() < 130
    assert np.asarray(a)[10:50].mean() > 235


def test_scan_texture_preserves_a_sharp_ink_edge():
    np = pytest.importorskip("numpy")
    image = pytest.importorskip("PIL.Image")
    from vanguard.ink_scan import scan_texture

    source = image.new("RGB", (160, 100), "white")
    for x in range(20, 140):
        for y in range(40, 50):
            source.putpixel((x, y), (22, 40, 88))
    result = np.asarray(scan_texture(source, 41)).astype(float).mean(axis=2)
    assert result[44:46, 30:130].mean() < 90
    assert result[39, 30:130].mean() - result[40, 30:130].mean() > 170


def test_metrics_measure_ink_and_handle_blank():
    image = pytest.importorskip("PIL.Image")
    from vanguard.ink_scan import ink_metrics

    blank = ink_metrics(image.new("RGB", (120, 80), "white"))
    assert blank["ink_fraction"] == 0
    assert blank["line_count"] == 0
    source = image.new("RGB", (120, 80), "white")
    for x in range(10, 110):
        source.putpixel((x, 30 + x//20), (22, 40, 88))
    metrics = ink_metrics(source)
    assert 0 < metrics["ink_fraction"] < 1
    assert metrics["line_count"] == 1
    assert metrics["ink_darkness_p50"] > 100


def test_texture_pdf_contains_raster_pages():
    pytest.importorskip("reportlab")
    image = pytest.importorskip("PIL.Image")
    from vanguard.ink_scan import scan_pdf

    data = scan_pdf([image.new("RGB", (120, 170), "white")])
    assert data.startswith(b"%PDF")
    assert b"/Subtype /Image" in data


def test_handwriting_exports_texture_and_report(tmp_path):
    pytest.importorskip("fontTools")
    pytest.importorskip("matplotlib")
    pytest.importorskip("reportlab")
    from vanguard.cli import main

    bank = tmp_path / "bank.svg"
    bank.write_text('<svg xmlns="http://www.w3.org/2000/svg"><symbol data-text="а">'
                    '<path d="M4 50 L30 50 L30 75 L4 75 Z"/></symbol></svg>', encoding="utf-8")
    doc = tmp_path / "doc.json"
    doc.write_text('{"title":"а","blocks":[{"text":"а"}]}', encoding="utf-8")
    stem = tmp_path / "result"
    assert main(["document", "handwriting", str(doc), "--glyphs", str(bank), "--output", str(stem),
                 "--format", "pdf", "png", "--scan-texture", "--ink-report", "--seed", "41", "--dpi", "72"]) == 0
    assert (tmp_path / "result.pdf").read_bytes().startswith(b"%PDF")
    assert (tmp_path / "result.png").is_file()
    assert (tmp_path / "result-ink-report.json").is_file()
    assert main(["document", "ink-metrics", str(tmp_path / "result.png")]) == 0
