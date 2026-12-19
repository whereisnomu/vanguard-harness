import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

from PIL import Image, ImageDraw

from handwriting_studio.cli import main
from handwriting_studio.core.bank import extract_freeform, export_bank, read_json
from handwriting_studio.core.layout import make_layout, validate_layout


def sample_image():
    image = Image.new("L", (800, 300), 255)
    draw = ImageDraw.Draw(image)
    draw.line([(80, 110), (105, 55), (125, 108), (145, 62), (165, 105)], fill=20, width=5)
    return image


class CoreTests(unittest.TestCase):
    def test_layout_integrity(self):
        layout = make_layout(set_name="basic")
        self.assertEqual(validate_layout(layout), layout)
        layout["pages"][0]["cells"][0]["text"] = "другое"
        with self.assertRaises(ValueError):
            validate_layout(layout)

    def test_standalone_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sample_image().save(root / "scan.png")
            extract_freeform(root / "scan.png", None, root / "review")
            records = read_json(root / "review" / "manifest.json")["candidates"]
            decisions = {records[0]["id"]: {"action": "accept", "text": "газ"}}
            result = export_bank(root / "review", decisions, root / "profile", text="газ")
            self.assertEqual(result["accepted"], 1)
            self.assertTrue((root / "profile" / "preview.pdf").read_bytes().startswith(b"%PDF"))
            self.assertIn(b"data-text", (root / "profile" / "bank.svg").read_bytes())
            self.assertEqual(json.loads((root / "profile" / "profile.json").read_text(encoding="utf-8"))
                             ["accepted_count"], 1)
            with self.assertRaises(ValueError):
                export_bank(root / "review", {}, root / "empty")
    def test_export_portable_skill(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            target = Path(tmp) / "skill"
            self.assertEqual(main(["skill", "--output", str(target)]), 0)
            self.assertIn("name: handwriting-studio", (target / "SKILL.md").read_text(encoding="utf-8"))
