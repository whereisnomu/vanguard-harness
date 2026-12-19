import unittest
from vanguard.handwriting_onboarding.geometry import perspective_coefficients, project


class PerspectiveTests(unittest.TestCase):
    def test_projective_round_trip(self):
        page = [(18, 18), (577, 18), (577, 824), (18, 824)]
        photo = [(55, 42), (650, 73), (611, 930), (31, 884)]
        forward = perspective_coefficients(page, photo)
        reverse = perspective_coefficients(photo, page)
        for a, b in zip(page, photo):
            for actual, expected in zip(project(forward, a), b):
                self.assertAlmostEqual(actual, expected, places=7)
        point = (230, 415)
        for actual, expected in zip(project(reverse, project(forward, point)), point):
            self.assertAlmostEqual(actual, expected, places=7)

    def test_bad_quads_are_rejected(self):
        square = [(0, 0), (10, 0), (10, 10), (0, 10)]
        for bad in (
            [(0, 0)] * 4,
            [(0, 0), (10, 10), (10, 0), (0, 10)],
            list(reversed(square)),
            [(0, 0), (10, 0), (10, float("nan")), (0, 10)],
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                perspective_coefficients(square, bad)
