"""Geometry-only checks for printable onboarding sheets."""

import unittest
import xml.etree.ElementTree as ET

from vanguard.handwriting_onboarding.layout import MARKS, make_layout, validate_layout, worksheet_svg


class WorksheetLayoutTests(unittest.TestCase):
    def test_cells_are_unique_bounded_and_include_pairs(self):
        layout = make_layout(repeats=2)
        cells = [c for page in layout["pages"] for c in page["cells"]]
        self.assertEqual(len(cells), len({c["id"] for c in cells}))
        self.assertEqual(sum(c["text"] == "ст" for c in cells), 2)
        for cell in cells:
            x, y, r, b = cell["box"]
            self.assertTrue(0 < x < r < 595 and 0 < y < cell["baseline"] < b < 842)
            self.assertGreater(cell["baseline"] - cell["x_height"], y)
        self.assertEqual(validate_layout(layout), layout)

    def test_svg_and_tamper_detection(self):
        layout = make_layout(set_name="basic")
        root = ET.fromstring(worksheet_svg(layout, 1))
        self.assertEqual(root.attrib["viewBox"], "0 0 595 842")
        self.assertEqual(len(MARKS), 4)
        layout["pages"][0]["cells"][0]["text"] = "changed"
        with self.assertRaises(ValueError):
            validate_layout(layout)
        with self.assertRaises(ValueError):
            make_layout(repeats=True)


if __name__ == "__main__":
    unittest.main()
