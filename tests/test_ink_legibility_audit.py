"""Tests for the page-level handwriting legibility audit.

All images are synthetic and generated in the test temporary directory. No real
scans or personal data are used.
"""
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from vanguard.ink_legibility_audit import AuditError, run_audit

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "tools" / "handwriting-legibility-audit.py"


def _blank(path, size=(800, 600)):
    Image.new("L", size, 255).save(path)
    return path


def _draw_word(draw, x, top, body_height=24, letters=4, thickness=3, spacing=14,
               descender=0, dots=0, pad=2):
    """Draw a synthetic word from vertical strokes and return an ink bbox (exclusive right/bottom)."""
    right = x + (letters - 1) * spacing + thickness
    bottom = top + body_height
    for index in range(letters):
        sx = x + index * spacing
        draw.rectangle([sx, top, sx + thickness - 1, bottom - 1], fill=0)
    ink_top = top
    if descender:
        sx = x + (letters - 1) * spacing
        draw.rectangle([sx, bottom, sx + thickness - 1, bottom + descender - 1], fill=0)
        bottom += descender
    if dots:
        draw.rectangle([x, top - 7, x + 2, top - 5], fill=0)
        draw.rectangle([right - 3, top - 7, right - 1, top - 5], fill=0)
        ink_top = top - 7
    return [x - pad, ink_top - pad, right + pad, bottom + pad]


def _write_manifest(directory, pages, thresholds=None):
    directory.mkdir(parents=True, exist_ok=True)
    manifest = {"pages": pages}
    if thresholds is not None:
        manifest["thresholds"] = thresholds
    path = directory / "manifest.json"
    path.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    return path


def _word(word_id, line_id, bbox, text=None):
    entry = {"id": word_id, "line": line_id, "bbox": bbox}
    if text is not None:
        entry["text"] = text
    return entry


def _codes(report, page_index=0):
    return sorted(finding["code"] for finding in report["pages"][page_index]["findings"])


def _audit_clean(tmp_path, dpi=96, scale=1.0):
    size = (round(800 * scale), round(600 * scale))
    image_path = tmp_path / "page.png"
    image = Image.new("L", size, 255)
    draw = ImageDraw.Draw(image)
    t = max(1, round(3 * scale))
    spacing = round(14 * scale)
    lines = []
    for line_index, top in enumerate((round(45 * scale), round(140 * scale))):
        words = []
        for word_index, x in enumerate((round(60 * scale), round(180 * scale),
                                        round(300 * scale), round(420 * scale))):
            pad = round(2 * scale)
            bbox = _draw_word(draw, x, top, body_height=round(24 * scale), thickness=t,
                              spacing=spacing, pad=pad)
            words.append(_word(f"w{line_index}-{word_index}", f"l{line_index}", bbox))
        lines.append({"id": f"l{line_index}",
                      "bbox": [round(40 * scale), round(35 * scale) + line_index * round(100 * scale),
                               round(760 * scale), round(100 * scale) + line_index * round(100 * scale)],
                      "words": words})
    image.save(image_path)
    page = {"id": "page-1", "image": image_path.name, "dpi": dpi, "lines": lines}
    manifest = _write_manifest(tmp_path, [page])
    report = run_audit(manifest, tmp_path / "audit")
    return report, manifest, image_path


def test_clean_page_has_no_findings_and_reports_ids():
    pytest.importorskip("PIL")
    import tempfile

    with tempfile.TemporaryDirectory() as raw:
        tmp = Path(raw)
        report, _, _ = _audit_clean(tmp)
    assert report["schema"] == "handwriting-legibility-audit/1"
    assert report["thresholds"]["min_word_gap"]["unit"]
    page = report["pages"][0]
    assert page["id"] == "page-1"
    assert page["findings"] == []
    assert page["image"] == "page.png"
    assert page["lines"][0]["height_status"] == "ok"
    words = page["lines"][0]["words"]
    assert [word["id"] for word in words] == ["w0-0", "w0-1", "w0-2", "w0-3"]
    assert all(word["height_status"] == "ok" for word in words)
    assert all(isinstance(word["components"], int) for word in words)
    assert all(isinstance(word["sharp_width_jumps"], int) for word in words)
    assert report["summary"]["warnings"] == 0


def test_small_word_is_flagged_against_line_median(tmp_path):
    image = Image.new("L", (600, 300), 255)
    draw = ImageDraw.Draw(image)
    words = []
    for word_id, x, height, top in (("w1", 60, 24, 50), ("w2", 180, 12, 62), ("w3", 300, 24, 50)):
        bbox = _draw_word(draw, x, top, body_height=height)
        words.append(_word(word_id, "l1", bbox))
    image.save(tmp_path / "page.png")
    manifest = _write_manifest(tmp_path, [{
        "id": "p1", "image": "page.png", "dpi": 96,
        "lines": [{"id": "l1", "bbox": [40, 35, 420, 90], "words": words}],
    }])
    report = run_audit(manifest, tmp_path / "out")
    findings = report["pages"][0]["findings"]
    assert [finding["code"] for finding in findings] == ["small_word_height"]
    finding = findings[0]
    assert finding["severity"] == "warning"
    assert finding["area_ids"] == ["w2"]
    assert finding["measured"]["unit"] == "px"
    assert finding["measured"]["value"] == pytest.approx(12, abs=1)
    assert finding["threshold"]["unit"] == "ratio"
    metrics = report["pages"][0]["lines"][0]["words"][1]
    assert metrics["height_ratio"] == pytest.approx(0.5, abs=0.05)


def test_line_with_two_words_returns_insufficient_data(tmp_path):
    image = Image.new("L", (600, 300), 255)
    draw = ImageDraw.Draw(image)
    words = []
    for word_id, x in (("w1", 60), ("w2", 180)):
        words.append(_word(word_id, "l1", _draw_word(draw, x, 50, body_height=24)))
    image.save(tmp_path / "page.png")
    manifest = _write_manifest(tmp_path, [{
        "id": "p1", "image": "page.png", "dpi": 96,
        "lines": [{"id": "l1", "bbox": [40, 35, 400, 90], "words": words}],
    }])
    report = run_audit(manifest, tmp_path / "out")
    line = report["pages"][0]["lines"][0]
    assert line["height_status"] == "insufficient_data"
    assert line["words"][0]["height_status"] == "insufficient_data"
    assert line["words"][0]["height_ratio"] is None
    assert report["pages"][0]["findings"] == []
    report_md = (tmp_path / "out" / "report.md").read_text(encoding="utf-8")
    assert "недостаточно данных" in report_md


def test_dots_and_descenders_do_not_create_false_small_word(tmp_path):
    image = Image.new("L", (600, 300), 255)
    draw = ImageDraw.Draw(image)
    words = [
        _word("desc", "l1", _draw_word(draw, 60, 50, body_height=24, descender=16)),
        _word("dots", "l1", _draw_word(draw, 180, 50, body_height=24, dots=1)),
        _word("plain", "l1", _draw_word(draw, 300, 50, body_height=24)),
    ]
    image.save(tmp_path / "page.png")
    manifest = _write_manifest(tmp_path, [{
        "id": "p1", "image": "page.png", "dpi": 96,
        "lines": [{"id": "l1", "bbox": [40, 30, 450, 100], "words": words}],
    }])
    report = run_audit(manifest, tmp_path / "out")
    assert report["pages"][0]["findings"] == []
    metrics = {word["id"]: word for word in report["pages"][0]["lines"][0]["words"]}
    assert metrics["desc"]["body_height_px"] == pytest.approx(24, abs=1)
    assert metrics["desc"]["raw_ink_height_px"] > metrics["desc"]["body_height_px"]
    assert metrics["dots"]["body_height_px"] == pytest.approx(24, abs=1)
    assert metrics["dots"]["raw_ink_height_px"] > metrics["dots"]["body_height_px"]
    assert metrics["plain"]["body_height_px"] == pytest.approx(24, abs=1)


def test_close_words_are_flagged_by_ink_gap(tmp_path):
    image = Image.new("L", (500, 200), 255)
    draw = ImageDraw.Draw(image)
    first = _draw_word(draw, 60, 50, body_height=24, pad=0)
    second = _draw_word(draw, 106, 50, body_height=24, pad=0)
    third = _draw_word(draw, 200, 50, body_height=24, pad=0)
    words = [_word("w1", "l1", first), _word("w2", "l1", second), _word("w3", "l1", third)]
    image.save(tmp_path / "page.png")
    manifest = _write_manifest(tmp_path, [{
        "id": "p1", "image": "page.png", "dpi": 96,
        "lines": [{"id": "l1", "bbox": [40, 35, 300, 90], "words": words}],
    }])
    report = run_audit(manifest, tmp_path / "out")
    findings = report["pages"][0]["findings"]
    assert [finding["code"] for finding in findings] == ["small_word_gap"]
    assert findings[0]["area_ids"] == ["w1", "w2"]
    assert findings[0]["measured"]["value"] == pytest.approx(1, abs=0.01)
    assert findings[0]["measured"]["unit"] == "px"


def test_overlapping_word_boxes_without_ink_overlap_is_only_ambiguous(tmp_path):
    image = Image.new("L", (500, 200), 255)
    draw = ImageDraw.Draw(image)
    _draw_word(draw, 60, 50, body_height=24, pad=0)
    _draw_word(draw, 130, 50, body_height=24, pad=0)
    words = [
        _word("w1", "l1", [50, 40, 120, 76]),
        _word("w2", "l1", [110, 40, 180, 76]),
    ]
    image.save(tmp_path / "page.png")
    manifest = _write_manifest(tmp_path, [{
        "id": "p1", "image": "page.png", "dpi": 96,
        "lines": [{"id": "l1", "bbox": [30, 30, 300, 90], "words": words}],
    }])
    report = run_audit(manifest, tmp_path / "out")
    codes = _codes(report)
    assert codes == ["word_box_overlap"]
    assert "word_ink_overlap" not in codes
    assert "small_word_gap" not in codes


def test_overlapping_words_with_shared_ink_are_flagged(tmp_path):
    image = Image.new("L", (500, 200), 255)
    draw = ImageDraw.Draw(image)
    _draw_word(draw, 60, 50, body_height=24, pad=0)
    _draw_word(draw, 100, 50, body_height=24, pad=0)
    words = [
        _word("w1", "l1", [55, 40, 110, 76]),
        _word("w2", "l1", [95, 40, 150, 76]),
    ]
    image.save(tmp_path / "page.png")
    manifest = _write_manifest(tmp_path, [{
        "id": "p1", "image": "page.png", "dpi": 96,
        "lines": [{"id": "l1", "bbox": [30, 30, 300, 90], "words": words}],
    }])
    report = run_audit(manifest, tmp_path / "out")
    findings = report["pages"][0]["findings"]
    assert [finding["code"] for finding in findings] == ["word_ink_overlap"]
    assert findings[0]["area_ids"] == ["w1", "w2"]
    assert findings[0]["measured"]["value"] > 0
    assert findings[0]["measured"]["unit"] == "pixels"


def test_overlapping_lines_are_flagged(tmp_path):
    image = Image.new("L", (600, 300), 255)
    draw = ImageDraw.Draw(image)
    lines = []
    for line_id, top, box in (("l1", 40, [30, 35, 500, 70]), ("l2", 60, [30, 60, 500, 90])):
        words = [_word(f"{line_id}-w1", line_id, _draw_word(draw, 60, top, body_height=24)),
                 _word(f"{line_id}-w2", line_id, _draw_word(draw, 180, top, body_height=24))]
        lines.append({"id": line_id, "bbox": box, "words": words})
    image.save(tmp_path / "page.png")
    manifest = _write_manifest(tmp_path, [{"id": "p1", "image": "page.png", "dpi": 96, "lines": lines}])
    report = run_audit(manifest, tmp_path / "out")
    findings = [finding for finding in report["pages"][0]["findings"]
                if finding["code"].startswith("line")]
    assert [finding["code"] for finding in findings] == ["line_overlap"]
    assert findings[0]["area_ids"] == ["l1", "l2"]
    assert findings[0]["measured"]["value"] > 0


def test_line_gap_and_ink_between_lines(tmp_path):
    image = Image.new("L", (600, 400), 255)
    draw = ImageDraw.Draw(image)
    lines = []
    for line_id, top, box in (("l1", 40, [30, 35, 500, 66]), ("l2", 70, [30, 67, 500, 100])):
        words = [_word(f"{line_id}-w1", line_id, _draw_word(draw, 60, top, body_height=24)),
                 _word(f"{line_id}-w2", line_id, _draw_word(draw, 180, top, body_height=24))]
        lines.append({"id": line_id, "bbox": box, "words": words})
    image.save(tmp_path / "page.png")
    manifest = _write_manifest(tmp_path, [{"id": "p1", "image": "page.png", "dpi": 96, "lines": lines}])
    report = run_audit(manifest, tmp_path / "out")
    codes = [finding["code"] for finding in report["pages"][0]["findings"] if "line" in finding["code"]
             or finding["code"] == "small_line_gap"]
    assert codes == ["small_line_gap"]

    # Ink in the white band between two non-overlapping lines.
    image = Image.new("L", (600, 400), 255)
    draw = ImageDraw.Draw(image)
    lines = []
    for line_id, top, box in (("l1", 40, [30, 35, 500, 66]), ("l2", 80, [30, 75, 500, 110])):
        words = [_word(f"{line_id}-w1", line_id, _draw_word(draw, 60, top, body_height=24)),
                 _word(f"{line_id}-w2", line_id, _draw_word(draw, 180, top, body_height=24))]
        lines.append({"id": line_id, "bbox": box, "words": words})
    draw.rectangle([200, 70, 209, 71], fill=0)
    image.save(tmp_path / "page2.png")
    manifest = _write_manifest(tmp_path, [{"id": "p2", "image": "page2.png", "dpi": 96, "lines": lines}])
    report = run_audit(manifest, tmp_path / "out2")
    findings = [finding for finding in report["pages"][0]["findings"]
                if finding["code"] == "ink_between_lines"]
    assert len(findings) == 1
    assert findings[0]["area_ids"] == ["l1", "l2"]
    assert findings[0]["measured"]["value"] == pytest.approx(20, abs=2)
    assert findings[0]["measured"]["unit"] == "pixels"


def test_edges_empty_area_noise_and_out_of_bounds(tmp_path):
    image = Image.new("L", (300, 200), 255)
    draw = ImageDraw.Draw(image)
    draw.rectangle([0, 80, 2, 120], fill=0)       # ink at the left edge
    draw.point((299, 0), fill=0)                   # single noise pixel at another edge
    draw.point((240, 60), fill=0)                  # single noise pixel inside a word box
    image.save(tmp_path / "page.png")
    words = [
        _word("empty", "l1", [150, 50, 220, 90]),
        _word("noisy", "l1", [230, 50, 280, 90]),
    ]
    manifest = _write_manifest(tmp_path, [{
        "id": "p1", "image": "page.png", "dpi": 96,
        "lines": [{"id": "l1", "bbox": [140, 40, 290, 100], "words": words}],
    }])
    report = run_audit(manifest, tmp_path / "out")
    findings = report["pages"][0]["findings"]
    codes = sorted(finding["code"] for finding in findings)
    assert codes == ["empty_word_area", "empty_word_area", "ink_at_page_edge"]
    edge = next(finding for finding in findings if finding["code"] == "ink_at_page_edge")
    assert edge["area_kind"] == "page"
    assert edge["context"]["edges"] == ["left"]
    empty_ids = sorted(finding["area_ids"][0] for finding in findings
                       if finding["code"] == "empty_word_area")
    assert empty_ids == ["empty", "noisy"]

    # A word box that extends beyond the right image edge is reported.
    image = Image.new("L", (300, 200), 255)
    draw = ImageDraw.Draw(image)
    draw.rectangle([260, 60, 280, 80], fill=0)
    image.save(tmp_path / "edge.png")
    manifest = _write_manifest(tmp_path, [{
        "id": "p2", "image": "edge.png", "dpi": 96,
        "lines": [{"id": "l1", "bbox": [20, 20, 280, 100],
                   "words": [_word("w1", "l1", [250, 50, 350, 90])]}],
    }])
    report = run_audit(manifest, tmp_path / "out2")
    assert "area_out_of_bounds" in _codes(report)
    finding = next(f for f in report["pages"][0]["findings"] if f["code"] == "area_out_of_bounds")
    assert finding["area_ids"] == ["w1"]
    assert finding["measured"]["value"] == pytest.approx(50, abs=0.01)


def _build_scaled_page(directory, scale, dpi, name="page.png"):
    size = (round(800 * scale), round(600 * scale))
    image = Image.new("L", size, 255)
    draw = ImageDraw.Draw(image)
    t = max(1, round(3 * scale))
    spacing = round(14 * scale)
    pad = round(2 * scale)
    words = []
    for word_id, x, height, top in (("w1", 60, 24, 50), ("w2", 180, 12, 62), ("w3", 300, 24, 50)):
        bbox = _draw_word(draw, round(x * scale), round(top * scale),
                          body_height=round(height * scale), thickness=t, spacing=spacing, pad=pad)
        words.append(_word(word_id, "l1", bbox))
    image.save(directory / name)
    line = {"id": "l1", "bbox": [round(40 * scale), round(35 * scale),
                                 round(400 * scale), round(90 * scale)], "words": words}
    return {"id": f"p-{dpi}", "image": name, "dpi": dpi, "lines": [line]}


def test_same_physical_page_at_two_dpi_is_comparable(tmp_path):
    low = tmp_path / "low"
    high = tmp_path / "high"
    low.mkdir()
    high.mkdir()
    low_page = _build_scaled_page(low, 1.0, 96)
    high_page = _build_scaled_page(high, 2.0, 192)
    low_manifest = _write_manifest(low, [low_page])
    high_manifest = _write_manifest(high, [high_page])
    low_report = run_audit(low_manifest, low / "out")
    high_report = run_audit(high_manifest, high / "out")
    low_findings = low_report["pages"][0]["findings"]
    high_findings = high_report["pages"][0]["findings"]
    assert [f["code"] for f in low_findings] == [f["code"] for f in high_findings]
    assert [f["code"] for f in low_findings] == ["small_word_height"]
    low_value = low_findings[0]["measured"]["value"]
    high_value = high_findings[0]["measured"]["value"]
    assert high_value == pytest.approx(low_value * 2, abs=2)
    assert high_report["pages"][0]["scale"] == pytest.approx(2.0)
    assert low_report["pages"][0]["scale"] == pytest.approx(1.0)


def _simple_manifest(tmp_path, mutate=None):
    image = _blank(tmp_path / "page.png", (400, 300))
    page = {
        "id": "p1", "image": "page.png", "dpi": 96,
        "lines": [{"id": "l1", "bbox": [20, 20, 380, 100],
                   "words": [_word("w1", "l1", [40, 40, 120, 80])]}],
    }
    manifest = {"pages": [page]}
    if mutate is not None:
        mutate(manifest)
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    return path, image


def _error_codes(exc):
    return [error["code"] for error in exc.value.errors]


def test_missing_image_file_raises(tmp_path):
    manifest, _ = _simple_manifest(tmp_path, lambda m: m["pages"][0].update(image="nope.png"))
    with pytest.raises(AuditError) as exc:
        run_audit(manifest, tmp_path / "out")
    assert "missing_file" in _error_codes(exc)
    assert all(error["severity"] == "error" for error in exc.value.errors)


def test_duplicate_word_id_raises(tmp_path):
    def mutate(manifest):
        words = manifest["pages"][0]["lines"][0]["words"]
        words.append(_word("w1", "l1", [200, 40, 280, 80]))
    manifest, _ = _simple_manifest(tmp_path, mutate)
    with pytest.raises(AuditError) as exc:
        run_audit(manifest, tmp_path / "out")
    assert "duplicate_id" in _error_codes(exc)


def test_invalid_bbox_raises(tmp_path):
    def mutate(manifest):
        manifest["pages"][0]["lines"][0]["words"][0]["bbox"] = [120, 40, 40, 80]
    manifest, _ = _simple_manifest(tmp_path, mutate)
    with pytest.raises(AuditError) as exc:
        run_audit(manifest, tmp_path / "out")
    assert "invalid_bbox" in _error_codes(exc)


def test_unknown_line_reference_raises(tmp_path):
    def mutate(manifest):
        manifest["pages"][0]["lines"][0]["words"][0]["line"] = "missing-line"
    manifest, _ = _simple_manifest(tmp_path, mutate)
    with pytest.raises(AuditError) as exc:
        run_audit(manifest, tmp_path / "out")
    assert "unknown_line" in _error_codes(exc)


def test_path_escape_is_rejected(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    _blank(tmp_path / "outside.png", (100, 100))
    manifest, _ = _simple_manifest(project, lambda m: m["pages"][0].update(image="../outside.png"))
    with pytest.raises(AuditError) as exc:
        run_audit(manifest, tmp_path / "out")
    assert "path_outside_manifest" in _error_codes(exc)


def test_cli_invalid_manifest_returns_nonzero_and_writes_error_report(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    manifest, _ = _simple_manifest(project, lambda m: m["pages"][0]["lines"][0]["words"][0].
                                   update(bbox=[120, 40, 40, 80]))
    output = tmp_path / "audit-out"
    result = subprocess.run([sys.executable, str(TOOL), "--manifest", str(manifest),
                             "--output", str(output)], capture_output=True, text=True,
                            encoding="utf-8", errors="replace")
    assert result.returncode != 0
    assert "invalid_bbox" in result.stderr
    report_path = output / "report.json"
    assert report_path.is_file()
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["status"] == "invalid"
    assert report["errors"][0]["severity"] == "error"
    assert report["errors"][0]["code"] == "invalid_bbox"
    assert not list(output.glob("overlay-*.png"))


def test_cli_valid_manifest_writes_outputs(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    image = Image.new("L", (400, 300), 255)
    draw = ImageDraw.Draw(image)
    bbox = _draw_word(draw, 40, 40, body_height=24)
    image.save(project / "page.png")
    page = {
        "id": "p1", "image": "page.png", "dpi": 96,
        "lines": [{"id": "l1", "bbox": [20, 20, 300, 100], "words": [_word("w1", "l1", bbox)]}],
    }
    manifest = _write_manifest(project, [page])
    output = tmp_path / "audit-out"
    result = subprocess.run([sys.executable, str(TOOL), "--manifest", str(manifest),
                             "--output", str(output)], capture_output=True, text=True,
                            encoding="utf-8", errors="replace")
    assert result.returncode == 0, result.stderr
    assert (output / "report.json").is_file()
    assert (output / "report.md").is_file()
    overlays = list(output.glob("overlay-*.png"))
    assert len(overlays) == 1


def test_output_is_reproducible_and_inputs_are_unchanged(tmp_path):
    image = Image.new("L", (600, 300), 255)
    draw = ImageDraw.Draw(image)
    words = []
    for word_id, x, height, top in (("w1", 60, 24, 50), ("w2", 180, 12, 62), ("w3", 300, 24, 50)):
        words.append(_word(word_id, "l1", _draw_word(draw, x, top, body_height=height)))
    image_path = tmp_path / "page.png"
    image.save(image_path)
    manifest = _write_manifest(tmp_path, [{
        "id": "p1", "image": "page.png", "dpi": 96,
        "lines": [{"id": "l1", "bbox": [40, 35, 420, 90], "words": words}],
    }])
    digests_before = {path: hashlib.sha256(path.read_bytes()).hexdigest()
                      for path in (manifest, image_path)}
    out1 = tmp_path / "out1"
    out2 = tmp_path / "out2"
    report1 = run_audit(manifest, out1)
    report2 = run_audit(manifest, out2)
    assert report1 == report2
    for name in ("report.json", "report.md"):
        assert (out1 / name).read_bytes() == (out2 / name).read_bytes()
    overlays1 = sorted(out1.glob("overlay-*.png"))
    overlays2 = sorted(out2.glob("overlay-*.png"))
    assert [p.name for p in overlays1] == [p.name for p in overlays2]
    for first, second in zip(overlays1, overlays2, strict=True):
        assert first.read_bytes() == second.read_bytes()
    digests_after = {path: hashlib.sha256(path.read_bytes()).hexdigest()
                     for path in (manifest, image_path)}
    assert digests_before == digests_after


def test_report_and_overlay_open(tmp_path):
    image = Image.new("L", (600, 300), 255)
    draw = ImageDraw.Draw(image)
    words = []
    for word_id, x, height, top in (("w1", 60, 24, 50), ("w2", 180, 12, 62), ("w3", 300, 24, 50)):
        words.append(_word(word_id, "l1", _draw_word(draw, x, top, body_height=height)))
    image.save(tmp_path / "page.png")
    manifest = _write_manifest(tmp_path, [{
        "id": "page-1", "image": "page.png", "dpi": 96,
        "lines": [{"id": "l1", "bbox": [40, 35, 420, 90], "words": words}],
    }])
    output = tmp_path / "out"
    run_audit(manifest, output)
    report = json.loads((output / "report.json").read_text(encoding="utf-8"))
    page = report["pages"][0]
    assert page["id"] == "page-1"
    overlay_path = output / page["overlay"]
    with Image.open(overlay_path) as overlay:
        overlay.load()
        assert overlay.size == (600, 300)
        assert overlay.mode == "RGB"
        with Image.open(tmp_path / "page.png") as source:
            assert overlay.tobytes() != source.convert("RGB").tobytes()
    markdown = (output / "report.md").read_text(encoding="utf-8")
    assert "page-1" in markdown
    assert "small_word_height" in markdown
    finding = page["findings"][0]
    assert {"code", "severity", "area_kind", "area_ids", "measured", "threshold", "message"} <= set(finding)
    assert finding["page_id"] == "page-1"
    assert finding["measured"]["unit"] == "px"
    assert finding["threshold"]["unit"] == "ratio"


def test_pillow_missing_gives_clear_error(tmp_path, monkeypatch):
    image = Image.new("L", (400, 300), 255)
    draw = ImageDraw.Draw(image)
    bbox = _draw_word(draw, 40, 40, body_height=24)
    image.save(tmp_path / "page.png")
    manifest = _write_manifest(tmp_path, [{
        "id": "p1", "image": "page.png", "dpi": 96,
        "lines": [{"id": "l1", "bbox": [20, 20, 300, 100], "words": [_word("w1", "l1", bbox)]}],
    }])
    monkeypatch.setitem(sys.modules, "PIL", None)
    monkeypatch.setitem(sys.modules, "PIL.Image", None)
    monkeypatch.setitem(sys.modules, "PIL.ImageDraw", None)
    with pytest.raises(AuditError) as exc:
        run_audit(manifest, tmp_path / "out")
    assert "pillow_missing" in _error_codes(exc)
    assert "Pillow" in exc.value.errors[0]["message"]


def test_comparative_examples_expected_and_actual_flags(tmp_path):
    """Three synthetic scenarios: compare expected and actual flag sets (including false positives)."""
    cases = []

    # Example 1: clean two-line page.
    clean_dir = tmp_path / "clean"
    clean_dir.mkdir()
    report, _, _ = _audit_clean(clean_dir)
    cases.append(("clean page", set(), set(_codes(report))))

    # Example 2: one short word and one close gap.
    case_dir = tmp_path / "short-and-close"
    case_dir.mkdir()
    image = Image.new("L", (500, 300), 255)
    draw = ImageDraw.Draw(image)
    short_line_words = []
    for word_id, x, height, top, pad in (("w1", 60, 24, 50, 2), ("w2", 180, 12, 62, 0),
                                         ("w3", 226, 24, 50, 0)):
        short_line_words.append(_word(word_id, "l1", _draw_word(
            draw, x, top, body_height=height, pad=pad)))
    image.save(case_dir / "page.png")
    manifest = _write_manifest(case_dir, [{
        "id": "p1", "image": "page.png", "dpi": 96,
        "lines": [{"id": "l1", "bbox": [40, 40, 320, 90], "words": short_line_words}],
    }])
    report = run_audit(manifest, case_dir / "out")
    cases.append(("short word + close gap", {"small_word_height", "small_word_gap"},
                  set(_codes(report))))

    # Example 3: overlapping lines, ink at page edge, empty word area.
    case_dir = tmp_path / "overlap-edge-empty"
    case_dir.mkdir()
    image = Image.new("L", (500, 400), 255)
    draw = ImageDraw.Draw(image)
    lines = []
    for line_id, top, box in (("l1", 60, [40, 52, 400, 95]), ("l2", 80, [40, 80, 400, 120])):
        line_words = []
        for word_id, x in ((f"{line_id}-w1", 60), (f"{line_id}-w2", 160)):
            line_words.append(_word(word_id, line_id, _draw_word(draw, x, top, body_height=24)))
        lines.append({"id": line_id, "bbox": box, "words": line_words})
    lines.append({"id": "l3", "bbox": [40, 200, 400, 240],
                  "words": [_word("empty", "l3", [60, 210, 120, 230])]})
    draw.rectangle([0, 250, 2, 300], fill=0)
    image.save(case_dir / "page.png")
    manifest = _write_manifest(case_dir, [{"id": "p3", "image": "page.png", "dpi": 96, "lines": lines}])
    report = run_audit(manifest, case_dir / "out")
    cases.append(("overlap + edge + empty",
                  {"line_overlap", "ink_at_page_edge", "empty_word_area"}, set(_codes(report))))

    table = "\n".join(f"{name}: expected={sorted(expected)} actual={sorted(actual)}"
                      for name, expected, actual in cases)
    for name, expected, actual in cases:
        false_positives = actual - expected
        missed = expected - actual
        assert not false_positives and not missed, f"{name}: {table}"


def test_lines_without_words_are_audited_without_word_scores(tmp_path):
    image = Image.new("L", (400, 200), 255)
    draw = ImageDraw.Draw(image)
    draw.rectangle([0, 80, 2, 100], fill=0)
    draw.rectangle([200, 72, 209, 73], fill=0)
    image.save(tmp_path / "page.png")
    manifest = _write_manifest(tmp_path, [{
        "id": "p1", "image": "page.png", "dpi": 96,
        "lines": [
            {"id": "l1", "bbox": [20, 20, 380, 60]},
            {"id": "l2", "bbox": [20, 100, 380, 140]},
        ],
    }])
    report = run_audit(manifest, tmp_path / "out")
    findings = report["pages"][0]["findings"]
    codes = sorted(finding["code"] for finding in findings)
    assert codes == ["ink_at_page_edge", "ink_between_lines"]
    assert all(finding["area_kind"] != "word" for finding in findings)
    line = report["pages"][0]["lines"][0]
    assert line["height_status"] == "insufficient_data"
    assert line["words"] == []


def test_threshold_override_is_validated_and_applied(tmp_path):
    image = Image.new("L", (500, 200), 255)
    draw = ImageDraw.Draw(image)
    first = _draw_word(draw, 60, 50, body_height=24, pad=0)
    second = _draw_word(draw, 106, 50, body_height=24, pad=0)
    image.save(tmp_path / "page.png")
    page = {"id": "p1", "image": "page.png", "dpi": 96,
            "lines": [{"id": "l1", "bbox": [40, 35, 300, 90],
                       "words": [_word("w1", "l1", first), _word("w2", "l1", second)]}]}
    manifest = _write_manifest(tmp_path, [page], thresholds={"min_word_gap": 0.5})
    report = run_audit(manifest, tmp_path / "out")
    assert report["pages"][0]["findings"] == []
    assert report["thresholds"]["min_word_gap"]["value"] == 0.5

    bad_manifest = _write_manifest(tmp_path, [page], thresholds={"min_word_gap": -1})
    with pytest.raises(AuditError) as exc:
        run_audit(bad_manifest, tmp_path / "out2")
    assert "invalid_threshold" in _error_codes(exc)


def test_non_png_and_oversized_image_raise(tmp_path):
    image = Image.new("RGB", (100, 100), (255, 255, 255))
    image.save(tmp_path / "page.jpg", format="JPEG")
    manifest = _write_manifest(tmp_path, [{
        "id": "p1", "image": "page.jpg", "dpi": 96, "lines": [],
    }])
    with pytest.raises(AuditError) as exc:
        run_audit(manifest, tmp_path / "out")
    assert "invalid_image" in _error_codes(exc)

    wide = Image.new("L", (20001, 10), 255)
    wide.save(tmp_path / "wide.png")
    manifest = _write_manifest(tmp_path, [{
        "id": "p2", "image": "wide.png", "dpi": 96, "lines": [],
    }])
    with pytest.raises(AuditError) as exc:
        run_audit(manifest, tmp_path / "out2")
    assert "image_too_large" in _error_codes(exc)
