import math

import pytest


@pytest.mark.parametrize("angle", [-12, 0, 12])
def test_slant_estimate_on_known_strokes(angle):
    pytest.importorskip("numpy")
    Image = pytest.importorskip("PIL.Image")
    from PIL import ImageDraw
    from vanguard.ink_slant import estimate_slant

    image = Image.new("RGB", (340, 90), "white")
    draw = ImageDraw.Draw(image)
    dx = round(45*math.tan(math.radians(angle)))
    for x in range(25, 300, 30):
        draw.line((x, 65, x+dx, 20), fill="black", width=2)
    report = estimate_slant(image)
    assert report["median_slant_deg"] == pytest.approx(angle, abs=2)
    assert report["bands"][0]["relative_score_gap"] >= 0


def test_blank_scan_has_no_estimate():
    pytest.importorskip("numpy")
    Image = pytest.importorskip("PIL.Image")
    from vanguard.ink_slant import estimate_slant

    assert estimate_slant(Image.new("RGB", (100, 100), "white"))["median_slant_deg"] is None
