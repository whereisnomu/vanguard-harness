"""Exercise the local onboarding workflow with synthetic ink only."""

import contextlib
import io
from importlib.util import find_spec
import json
from pathlib import Path
import tempfile
import unittest

try:
    from PIL import Image, ImageDraw, ImageFont
    from matplotlib import get_data_path
except ImportError as exc:
    raise unittest.SkipTest("Install the handwriting extra for workflow tests") from exc
if not all(find_spec(name) for name in ("fontTools", "reportlab")):
    raise unittest.SkipTest("Install the handwriting extra for workflow tests")

from vanguard.cli import main
from vanguard.handwriting_onboarding.bank import load_candidates, read_json
from vanguard.handwriting_onboarding.freeform import segment_freeform
from vanguard.handwriting_onboarding.layout import MARKS
from vanguard.handwriting import load_glyphs


def synthetic_page(layout, number):
    page = Image.new("L", (1190, 1684), 255)
    draw = ImageDraw.Draw(page)
    for x, y, size in MARKS:
        draw.rectangle(
            ((x - size / 2) * 2, (y - size / 2) * 2, (x + size / 2) * 2, (y + size / 2) * 2), fill=0
        )
    for cell in layout["pages"][number - 1]["cells"]:
        x = cell["box"][0] * 2
        baseline = cell["baseline"] * 2
        draw.line(
            [
                (x + 12, baseline - 5),
                (x + 25, baseline - 38),
                (x + 40, baseline - 7),
                (x + 53, baseline - 31),
            ],
            fill=20,
            width=5,
        )
    return page


def cli(*args):
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        return main(["document", "ink-onboard", *[str(a) for a in args]])


class WorkflowTests(unittest.TestCase):
    def test_guided_end_to_end_and_integrity(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sheet, session, profile = (root / name for name in ("sheet", "session", "profile"))
            self.assertEqual(cli("sheet", "--output", sheet, "--set", "basic"), 0)
            layout = read_json(sheet / "layout.json")
            pages = {}
            wanted = {"а", "б", "ст"}
            ids = {}
            for page in layout["pages"]:
                for cell in page["cells"]:
                    if cell["text"] in wanted:
                        ids[cell["text"]] = cell["id"]
                        pages[page["number"]] = True
            args = []
            for number in pages:
                photo = root / f"page-{number}.png"
                synthetic_page(layout, number).transpose(Image.Transpose.ROTATE_90).save(photo)
                args.extend(["--page", f"{number}={photo}"])
            self.assertEqual(cli("extract", "--layout", sheet / "layout.json", *args, "--output", session), 0)
            self.assertTrue((session / "review.html").is_file())
            _, candidates = load_candidates(session)
            self.assertGreater(len(candidates), 0)
            decisions = {key: {"action": "accept"} for key in ids.values()}
            decision_file = root / "decisions.json"
            decision_file.write_text(json.dumps(decisions), encoding="utf-8")
            self.assertEqual(
                cli(
                    "export",
                    "--session",
                    session,
                    "--decisions",
                    decision_file,
                    "--output",
                    profile,
                    "--text",
                    "аб ст",
                ),
                0,
            )
            bank = load_glyphs(profile / "bank.svg")
            self.assertEqual(set(bank), wanted)
            self.assertTrue((profile / "preview.pdf").read_bytes().startswith(b"%PDF"))
            self.assertTrue((profile / "preview-001.svg").is_file())
            report = read_json(profile / "profile.json")
            self.assertEqual(report["accepted_count"], 3)
            self.assertEqual(report["preview_coverage"]["missing_text"], [])
            self.assertEqual(
                cli("export", "--session", session, "--decisions", decision_file, "--output", profile), 2
            )
            document = root / "document.json"
            document.write_text(
                json.dumps({"title": "аб ст", "blocks": [{"text": "ст аб"}]}, ensure_ascii=False),
                encoding="utf-8",
            )
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                result = main(
                    [
                        "document",
                        "handwriting",
                        str(document),
                        "--glyphs",
                        str(profile / "bank.svg"),
                        "--output",
                        str(root / "render"),
                        "--format",
                        "svg",
                        "pdf",
                    ]
                )
            self.assertEqual(result, 0)
            self.assertTrue((root / "render.svg").is_file())
            self.assertTrue((root / "render.pdf").read_bytes().startswith(b"%PDF"))
            self.assertEqual(
                cli(
                    "export",
                    "--session",
                    session,
                    "--decisions",
                    decision_file,
                    "--output",
                    root / "missing",
                    "--text",
                    "ж",
                ),
                0,
            )
            self.assertFalse((root / "missing" / "preview.pdf").exists())
            self.assertEqual(
                read_json(root / "missing" / "profile.json")["preview_coverage"]["missing_text"], ["ж"]
            )
            crop = session / "crops" / f"{next(iter(ids.values()))}.png"
            crop.write_bytes(crop.read_bytes() + b"tamper")
            with self.assertRaisesRegex(ValueError, "fingerprint"):
                load_candidates(session)

    def test_freeform_requires_review_and_rejects_bad_transcripts(self):
        font = ImageFont.truetype(str(Path(get_data_path()) / "fonts" / "ttf" / "DejaVuSans.ttf"), 38)
        image = Image.new("L", (900, 400), 255)
        draw = ImageDraw.Draw(image)
        for y, words in ((45, ("тепло", "работа")), (210, ("цикл", "карно"))):
            for x, word in zip((50, 450), words):
                draw.text((x, y), word, font=font, fill=20)
        lines = ["тепло работа", "цикл карно"]
        crops = segment_freeform(image, lines)
        self.assertEqual([c["text"] for c in crops], ["тепло", "работа", "цикл", "карно"])
        self.assertTrue(all("estimated_geometry" in c["flags"] for c in crops))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image.save(root / "scan.png")
            (root / "lines.json").write_text(json.dumps(lines, ensure_ascii=False), encoding="utf-8")
            self.assertEqual(
                cli(
                    "freeform",
                    "--image",
                    root / "scan.png",
                    "--transcript",
                    root / "lines.json",
                    "--output",
                    root / "session",
                ),
                0,
            )
            _, records = load_candidates(root / "session")
            self.assertEqual(len(records), 4)
            (root / "decisions.json").write_text("{}", encoding="utf-8")
            self.assertEqual(
                cli(
                    "export",
                    "--session",
                    root / "session",
                    "--decisions",
                    root / "decisions.json",
                    "--output",
                    root / "empty",
                ),
                2,
            )
            decisions = {r["id"]: {"action": "accept"} for r in records}
            (root / "decisions.json").write_text(json.dumps(decisions), encoding="utf-8")
            self.assertEqual(
                cli(
                    "export",
                    "--session",
                    root / "session",
                    "--decisions",
                    root / "decisions.json",
                    "--output",
                    root / "profile",
                    "--text",
                    "тепло",
                ),
                0,
            )
            self.assertIn("тепло", load_glyphs(root / "profile" / "bank.svg"))
            self.assertEqual(cli("freeform", "--image", root / "scan.png", "--output", root / "manual"), 0)
            _, proposals = load_candidates(root / "manual")
            self.assertTrue(all("unlabeled" in r["flags"] for r in proposals))
            (root / "decisions.json").write_text(
                json.dumps({proposals[0]["id"]: {"action": "accept"}}), encoding="utf-8"
            )
            self.assertEqual(
                cli(
                    "export",
                    "--session",
                    root / "manual",
                    "--decisions",
                    root / "decisions.json",
                    "--output",
                    root / "unlabeled",
                ),
                2,
            )
            (root / "decisions.json").write_text(
                json.dumps({proposals[0]["id"]: {"action": "accept", "text": "тепло"}}), encoding="utf-8"
            )
            self.assertEqual(
                cli(
                    "export",
                    "--session",
                    root / "manual",
                    "--decisions",
                    root / "decisions.json",
                    "--output",
                    root / "labeled",
                    "--text",
                    "тепло",
                ),
                0,
            )
        with self.assertRaises(ValueError):
            segment_freeform(image, ["неверное", "число", "строк"])
        with self.assertRaises(ValueError):
            segment_freeform(image, ["<script>"])
