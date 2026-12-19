import unittest
from vanguard.handwriting_onboarding.features import measure_mask, summarize_features


class FeatureTests(unittest.TestCase):
    def test_slanted_connected_shape_and_summary(self):
        mask = [[0, 0, 0, 1, 0], [0, 0, 1, 0, 0], [0, 1, 0, 0, 0], [0, 0, 0, 0, 0]]
        feature = measure_mask(mask, baseline=3, x_height=3)
        self.assertEqual(feature["bbox_px"], [1, 0, 4, 3])
        self.assertEqual(feature["components_8_connected"], 1)
        self.assertGreater(feature["slant_dx_per_up_px"], 0)
        self.assertIn("touches_crop_edge", feature["flags"])
        summary = summarize_features([("а", feature), ("а", feature)])
        self.assertEqual(summary["а"]["sample_count"], 2)
        self.assertEqual(summary["а"]["metrics"]["width_xheight"]["mad"], 0)

    def test_empty_and_invalid_masks(self):
        self.assertEqual(measure_mask([[0]], baseline=1, x_height=1)["flags"], ["empty"])
        for mask in ([[1], [1, 0]], [[2]], [], [["1"]]):
            with self.assertRaises(ValueError):
                measure_mask(mask, baseline=1, x_height=1)
