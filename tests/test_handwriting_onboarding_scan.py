"""Synthetic worksheet photos. No personal scans are used."""

import tempfile
from pathlib import Path
import unittest

try:
    from PIL import Image, ImageDraw
except ImportError as exc:
    raise unittest.SkipTest("Install the handwriting extra for image tests") from exc

from vanguard.handwriting_onboarding.geometry import perspective_coefficients
from vanguard.handwriting_onboarding.layout import MARKS, make_layout
from vanguard.handwriting_onboarding.scan import crop_candidate, detect_marks, read_scan, rectify


def synthetic_page(layout, number=1):
    page = Image.new("L", (1190, 1684), 255)
    draw = ImageDraw.Draw(page)
    for x, y, size in MARKS:
        draw.rectangle(
            ((x - size / 2) * 2, (y - size / 2) * 2, (x + size / 2) * 2, (y + size / 2) * 2), fill=0
        )
    for cell in layout["pages"][number - 1]["cells"]:
        x, y, r, b = [v * 2 for v in cell["box"]]
        baseline = cell["baseline"] * 2
        # Connected, deliberately non-letter synthetic ink inside the writing area.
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


class ScanTests(unittest.TestCase):
    def test_perspective_and_rotation(self):
        layout = make_layout(set_name="basic")
        page = synthetic_page(layout)
        corners = [(95, 80), (1240, 120), (1270, 1740), (70, 1700)]
        src = [(0, 0), (1190, 0), (1190, 1684), (0, 1684)]
        coeff = perspective_coefficients(corners, src)
        photo = page.transform(
            (1360, 1850), Image.Transform.PERSPECTIVE, coeff, Image.Resampling.BICUBIC, fillcolor=255
        )
        for image in (photo, photo.transpose(Image.Transpose.ROTATE_90)):
            marks = detect_marks(image)
            self.assertEqual(len(marks), 4)
            rectified, _ = rectify(image)
            sample = crop_candidate(rectified, layout["pages"][0]["cells"][0], 1)
            self.assertGreater(sample["features"]["ink_pixels"], 50)
            self.assertNotIn("touches_crop_edge", sample["flags"])

    def test_selected_file_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "scan.png"
            synthetic_page(make_layout(set_name="basic")).save(path)
            image, digest = read_scan(path)
            self.assertEqual(image.size, (1190, 1684))
            self.assertEqual(len(digest), 64)
            with self.assertRaises(ValueError):
                read_scan("https://example.invalid/scan.png")
