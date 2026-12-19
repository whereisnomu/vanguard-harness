import unittest
import xml.etree.ElementTree as ET

from vanguard.handwriting_onboarding.review import apply_review
from vanguard.handwriting_onboarding.vectors import mask_to_form, reviewed_bank


class VectorTests(unittest.TestCase):
    def test_reviewed_connected_pair_renders_with_existing_layout(self):
        from vanguard.handwriting import _svg, layout

        mask = [[0] * 12 for _ in range(10)]
        for y in range(2, 8):
            mask[y][2] = mask[y][8] = 1
        for x in range(2, 9):
            mask[5][x] = 1
        candidates = [{"id": "p1", "text": "ст", "mask": mask, "baseline": 8, "x_height": 6}]
        self.assertEqual(reviewed_bank(apply_review(candidates, {})["accepted"]), {})
        accepted = apply_review(candidates, {"p1": {"action": "accept"}})["accepted"]
        bank = reviewed_bank(accepted)
        self.assertEqual(list(bank), ["ст"])
        self.assertEqual(bank["ст"][0][2], 75)
        pages = layout({"title": "ст", "blocks": []}, bank, seed=3)
        self.assertTrue(ET.fromstring(_svg(pages[0])).tag.endswith("svg"))

    def test_empty_and_out_of_bounds_rejected(self):
        for mask, label in (([[0, 0], [0, 0]], "а"), ([[1, 1], [1, 1]], "<")):
            with self.assertRaises(ValueError):
                mask_to_form(mask, baseline=2, x_height=1, label=label)
