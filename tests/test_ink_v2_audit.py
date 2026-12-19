"""Synthetic page fixtures for the opt-in render audit."""

import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

# Match pytest's src layout when running the documented unittest command.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))

from PIL import Image, ImageDraw

from handwriting_ink_v2.audit import Tesseract, run_audit


class RenderAuditTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.manifest = self.root / "manifest.json"
        self.output = self.root / "audit"
        self.expected = {"p1": {"text": {"l1": "Keep the sign", "l2": "Next step"},
                                "math": {"m1": r"\frac{x}{y}", "m2": "a_{i}"}}}
        self.make_page()

    def make_page(self, clipped=False, defective=False):
        image = Image.new("L", (160, 110), 255)
        draw = ImageDraw.Draw(image)
        if defective:
            draw.text((10, 10), "Keep the sine", fill=0)
            draw.text((10, 80), "x/y", fill=0)
        else:
            draw.text((10, 10), "Keep the sign", fill=0)
            draw.text((10, 42), "Next step", fill=0)
            draw.text((15, 70), "x", fill=0)
            draw.line((10, 85, 25, 85), fill=0)
            draw.text((15, 88), "y", fill=0)
            draw.text((40, 80), "a", fill=0)
            draw.text((48, 86), "i", fill=0)
        lines = [{"id": "l1", "bbox": [8, 8, 120, 32]},
                 {"id": "l2", "bbox": [8, 40, 120, 64]}]
        if clipped:
            draw.rectangle((0, 24, 25, 45), fill=0)
            lines[0]["bbox"] = [-5, 8, 120, 49]
        image.save(self.root / "page.png")
        self.manifest.write_text(json.dumps({"pages": [
            {"id": "p1", "image": "page.png", "dpi": 96, "lines": lines}
        ]}), encoding="utf-8")

    def audit(self, **kwargs):
        return run_audit(self.manifest, self.output, expected=self.expected, **kwargs)

    def test_seeded_structural_defects_without_ocr(self):
        self.make_page(defective=True)
        report = self.audit(render_metadata={"p1": {
            "text": {"l1": "Keep the sine"}, "math": {"m1": "x/y"},
        }})
        findings = report.get("correctness", {}).get("findings", [])
        self.assertEqual({(f["kind"], f["id"], f["code"]) for f in findings}, {
            ("text", "l1", "substituted"), ("text", "l2", "missing"),
            ("math", "m1", "structure_changed"), ("math", "m2", "missing"),
        })
        self.assertEqual(report["correctness"]["status"], "mismatch")
        self.assertEqual(report["availability"]["ocr"]["status"], "not_requested")
        self.assertEqual(report["legibility"]["findings"], [])

    def test_correct_render_metadata_is_structural_only(self):
        report = self.audit(render_metadata=self.expected)
        self.assertEqual(report["schema"], "handwriting-render-audit/1")
        self.assertEqual(report["correctness"], {"status": "unverified", "findings": []})
        self.assertTrue(report["legibility"]["manual_review_required"])
        self.assertEqual(report["legibility"]["status"], "no_flags")
        self.assertEqual(len(report["evidence"]), 4)
        self.assertEqual({(item["source"], item["comparison"]) for item in report["evidence"]},
                         {("render_metadata", "match")})
        self.assertTrue((self.output / "overlay-01-p1.png").is_file())

    def test_ocr_match_supports_prose_but_does_not_verify_math(self):
        def recognize(crop):
            self.assertEqual(crop.size, (112, 24))
            self.assertLess(crop.getextrema()[0], 255)
            return next(lines)

        lines = iter(["Keep\n the  sign", "Next step"])
        reader = Mock(side_effect=recognize)
        report = self.audit(render_metadata=self.expected, ocr=reader)
        self.assertEqual(reader.call_count, 2)
        self.assertEqual(report["availability"]["ocr"]["status"], "available")
        self.assertEqual(report["correctness"], {"status": "unverified", "findings": []})
        self.assertEqual({(item["kind"], item["comparison"]) for item in report["evidence"]
                          if item["source"] == "ocr"}, {("text", "match")})

        del self.expected["p1"]["math"]
        report = self.audit(ocr=Mock(side_effect=["Keep the sign", "Next step"]))
        self.assertEqual(report["correctness"]["status"], "ocr_match")

    def test_ocr_can_flag_pixel_text_despite_matching_metadata(self):
        self.make_page(defective=True)
        observed = {"p1": {"text": self.expected["p1"]["text"], "math": {"m1": "x/y"}}}
        report = self.audit(render_metadata=observed, ocr=Mock(side_effect=["Keep the sine", ""]))
        self.assertEqual(report["correctness"]["status"], "mismatch")
        self.assertEqual({(f["source"], f["id"], f["code"]) for f in report["correctness"]["findings"]}, {
            ("ocr", "l1", "substituted"), ("render_metadata", "m1", "structure_changed"),
            ("render_metadata", "m2", "missing"),
        })
        self.assertEqual(report["availability"]["ocr"]["status"], "partial")

    def test_clipping_and_overlap_are_visual_not_content_findings(self):
        self.make_page(clipped=True)
        reader = Mock(return_value="Next step")
        report = self.audit(render_metadata=self.expected, ocr=reader)
        self.assertEqual(report["correctness"], {"status": "unverified", "findings": []})
        self.assertEqual(report["legibility"]["status"], "review")
        self.assertEqual({f["code"] for f in report["legibility"]["findings"]},
                         {"area_out_of_bounds", "ink_at_page_edge", "line_overlap"})
        self.assertEqual(reader.call_count, 1)
        self.assertIn({"page_id": "p1", "kind": "text", "id": "l1", "source": "ocr",
                       "status": "inconclusive", "comparison": "not_checked"}, report["evidence"])

    def test_ocr_gaps_never_count_as_matching_content(self):
        for state, reader in (
            ("unavailable", Tesseract(self.root / "not-installed.exe")),
            ("failed", Mock(side_effect=subprocess.TimeoutExpired("ocr", 15))),
            ("inconclusive", Mock(return_value=" \n")),
        ):
            with self.subTest(state=state):
                report = self.audit(ocr=reader)
                self.assertEqual(report["availability"]["ocr"]["status"], state)
                self.assertEqual(report["availability"]["render_metadata"], ["unavailable"])
                self.assertEqual(report["correctness"], {"status": "unverified", "findings": []})
                self.assertEqual({e["comparison"] for e in report["evidence"]}, {"not_checked"})

    def test_selected_tesseract_receives_crop_bytes_and_never_uses_shell(self):
        executable = self.root / "tesseract.exe"
        with patch.object(Path, "is_file", return_value=True), patch("subprocess.run") as runner:
            runner.side_effect = [subprocess.CompletedProcess([], 0, stdout=b"Keep the sign\n"),
                                  subprocess.CompletedProcess([], 0, stdout=b"Next step\n")]
            report = self.audit(ocr=Tesseract(executable))
        self.assertEqual(report["availability"]["ocr"]["status"], "available")
        self.assertEqual(runner.call_count, 2)
        for call in runner.call_args_list:
            self.assertEqual(call.args[0], [str(executable.resolve()), "stdin", "stdout", "-l", "eng",
                                            "--psm", "7"])
            self.assertTrue(call.kwargs["input"].startswith(b"\x89PNG\r\n\x1a\n"))
            self.assertFalse(call.kwargs.get("shell", False))

    def test_explicit_empty_sections_and_unexpected_regions(self):
        report = self.audit(render_metadata={"p1": {"text": {}, "math": {
            "m1": r"\frac{x}{y}", "extra": "z"}}})
        self.assertEqual({(f["kind"], f["id"], f["code"])
                          for f in report["correctness"]["findings"]}, {
            ("text", "l1", "missing"), ("text", "l2", "missing"),
            ("math", "m2", "missing"), ("math", "extra", "unexpected"),
        })
        report = self.audit(render_metadata={"p1": {"text": {}}})
        self.assertEqual(report["availability"]["render_metadata"], ["available", "unavailable"])
        self.assertEqual({e["comparison"] for e in report["evidence"] if e["kind"] == "math"},
                         {"not_checked"})

    def test_missing_line_does_not_verify_text(self):
        self.expected["p1"]["text"]["unknown"] = "Not rendered"
        report = self.audit(ocr=Mock(side_effect=["Keep the sign", "Next step"]))
        self.assertEqual(report["availability"]["ocr"]["status"], "partial")
        self.assertEqual(report["correctness"]["status"], "unverified")
        self.assertIn({"page_id": "p1", "kind": "text", "id": "unknown", "source": "ocr",
                       "status": "unavailable", "comparison": "not_checked"}, report["evidence"])

    def test_invalid_page_and_backend_are_rejected(self):
        with self.assertRaises(ValueError):
            self.audit(render_metadata={"other": {"text": {}}})
        with self.assertRaises(ValueError):
            self.audit(ocr="remote")
        with self.assertRaises(ValueError):
            Tesseract(self.root / "tesseract.exe", language="eng --other")

    def test_local_language_can_be_selected(self):
        executable = self.root / "tesseract.exe"
        with patch.object(Path, "is_file", return_value=True), patch("subprocess.run") as runner:
            runner.return_value = subprocess.CompletedProcess([], 0, stdout=b"ok")
            self.assertEqual(Tesseract(executable, language="rus+eng")(Image.new("L", (2, 2))), "ok")
        self.assertIn("rus+eng", runner.call_args.args[0])
