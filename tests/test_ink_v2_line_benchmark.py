"""Offline synthetic line benchmark acceptance tests."""
import io
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from handwriting_ink_v2.line_benchmark import Artifact, LINES, LocalRunner, run_benchmark  # noqa: E402


class LineBenchmarkTests(unittest.TestCase):
    def test_repeatable_content_and_explicit_unavailability(self):
        first, second = run_benchmark(seed=41), run_benchmark(seed=41)
        self.assertEqual(first["fixture_sha256"], second["fixture_sha256"])
        self.assertEqual(first["renderer_sha256"], second["renderer_sha256"])
        self.assertEqual(first["neural_measured"], [])
        self.assertEqual(first["fixture_ids"], [key for key, _ in LINES])
        for name in ("legacy", "synthetic"):
            a, b = first["candidates"][name], second["candidates"][name]
            self.assertEqual(a["status"], "complete")
            self.assertEqual(a["summary"], b["summary"])
            for left, right in zip(a["lines"], b["lines"]):
                self.assertEqual(left["id"], right["id"])
                self.assertEqual(left["seed"], right["seed"])
                self.assertEqual(left["png_sha256"], right["png_sha256"])
                self.assertEqual(left["audit"], right["audit"])
                self.assertGreaterEqual(left["render_seconds"], 0)
                self.assertEqual(left["audit"]["correctness"], "unverified")
                self.assertTrue(left["audit"]["manual_review_required"])
                self.assertEqual(left["audit"]["ocr"], "not_requested")
                self.assertFalse(left["audit"]["blank"])
                self.assertEqual(left["audit"]["quality"], "unverified")
                self.assertIn("word_boxes_not_provided", left["audit"]["limitations"])
                self.assertIn("ocr_not_requested", left["audit"]["limitations"])
        for name in ("diffink", "graves-rnn", "diffusionpen"):
            self.assertEqual(first["candidates"][name]["status"], "unavailable")
            self.assertEqual(first["candidates"][name]["lines"], [])

    def test_approved_runner_mismatch_and_failure_are_visible(self):
        from PIL import Image
        data = io.BytesIO()
        Image.new("RGB", (200, 80), "white").save(data, format="PNG")
        calls = []

        def runner(text, seed):
            calls.append((text, seed))
            if len(calls) == 2:
                raise RuntimeError("private path must not enter report")
            return Artifact(data.getvalue(), "wrong text", load_seconds=0.25)

        result = run_benchmark(seed=41, runners={"diffink": LocalRunner("test/1", runner)})
        candidate = result["candidates"]["diffink"]
        self.assertEqual(candidate["status"], "incomplete")
        self.assertEqual(len(calls), len(LINES))
        self.assertEqual(candidate["lines"][0]["audit"]["correctness"], "mismatch")
        self.assertTrue(candidate["lines"][0]["audit"]["blank"])
        self.assertEqual(candidate["lines"][0]["status"], "unusable")
        self.assertEqual(candidate["lines"][0]["audit"]["legibility"], "review")
        self.assertEqual(candidate["lines"][0]["audit"]["quality"], "unusable")
        self.assertEqual(candidate["lines"][0]["load_seconds"], 0.25)
        self.assertEqual(candidate["lines"][1]["error_type"], "RuntimeError")
        self.assertNotIn("private path", str(result))
        self.assertEqual(result["neural_executed"], ["diffink"])
        self.assertEqual(result["neural_measured"], [])
        self.assertEqual(result["neural_quality_verified"], [])

    def test_nonblank_execution_is_not_quality_verification(self):
        from PIL import Image, ImageDraw
        image = Image.new("RGB", (200, 80), "white")
        ImageDraw.Draw(image).line((20, 20, 80, 20), fill="black", width=3)
        data = io.BytesIO()
        image.save(data, format="PNG")
        runner = LocalRunner("synthetic-stub/1", lambda *_: Artifact(data.getvalue()))
        result = run_benchmark(runners={"graves-rnn": runner})
        row = result["candidates"]["graves-rnn"]["lines"][0]
        self.assertEqual(row["status"], "measured")
        self.assertEqual(row["audit"]["quality"], "unverified")
        self.assertEqual(row["audit"]["correctness"], "unverified")
        self.assertEqual(result["neural_executed"], ["graves-rnn"])
        self.assertEqual(result["neural_measured"], ["graves-rnn"])
        self.assertEqual(result["neural_quality_verified"], [])

    def test_reject_invalid_configuration_and_artifact(self):
        with self.assertRaises(ValueError):
            run_benchmark(seed=True)
        with self.assertRaises(ValueError):
            run_benchmark(runners={"unknown": LocalRunner("v", lambda *_: None)})
        with self.assertRaises(ValueError):
            run_benchmark(runners={"diffink": LocalRunner("", lambda *_: None)})
        result = run_benchmark(runners={"graves-rnn": LocalRunner("v", lambda *_: Artifact(b"bad"))})
        self.assertEqual(result["candidates"]["graves-rnn"]["status"], "incomplete")
        self.assertEqual(result["neural_measured"], [])


if __name__ == "__main__":
    unittest.main()
