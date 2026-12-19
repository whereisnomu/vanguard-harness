"""Reproducible scan texture and descriptive raster measurements."""
import io
import math

MAX_PIXELS = 16_000_000


def _image_array(image):
    import numpy as np

    if image.width * image.height > MAX_PIXELS or min(image.size) < 1:
        raise ValueError("Image must contain 1..16 million pixels")
    return np.asarray(image.convert("RGB"))


def scan_texture(image, seed=0):
    """Simulate mild paper illumination and ink density variation at raster output."""
    import numpy as np
    from PIL import Image, ImageFilter

    pixels = _image_array(image).astype(np.float32)
    height, width = pixels.shape[:2]
    rng = np.random.default_rng(seed % (2**64))

    def field(step):
        small = rng.standard_normal((max(2, height//step), max(2, width//step))).astype("float32")
        return np.asarray(Image.fromarray(small).resize((width, height), Image.Resampling.BICUBIC))

    paper = field(100)
    density = np.clip((255-pixels.min(axis=2))/150, 0, 1)
    local = field(18)
    grain = rng.standard_normal((height, width)).astype("float32")
    light = (251.5 + 1.4*paper + (1.0+2.7*density)*grain
             + density*(20 + 6*local))
    pixels += (light-255)[:, :, None]
    pixels[:, :, 2] += .7*(1-density)
    result = Image.fromarray(np.clip(pixels, 0, 255).astype("uint8"))
    return result.filter(ImageFilter.GaussianBlur(radius=.38))


def ink_metrics(image):
    """Describe visible ink, local density and approximate baseline drift in pixels."""
    import numpy as np

    pixels = _image_array(image).astype(np.float32)
    gray = .299*pixels[:, :, 0] + .587*pixels[:, :, 1] + .114*pixels[:, :, 2]
    threshold = max(80, min(200, int(np.percentile(gray, 95))-55))
    mask = gray < threshold
    height, width = mask.shape
    result = dict(width=width, height=height, threshold=threshold, ink_fraction=0,
                  ink_darkness_p10=0, ink_darkness_p50=0, ink_darkness_p90=0,
                  edge_fraction=0, occupied_tile_density_cv=0, line_count=0,
                  median_baseline_residual_px=0, median_abs_slope_deg=0)
    if not mask.any():
        return result
    darkness = 255-gray[mask]
    p10, p50, p90 = np.percentile(darkness, [10, 50, 90])
    interior = (mask[1:-1, 1:-1] & mask[:-2, 1:-1] & mask[2:, 1:-1]
                & mask[1:-1, :-2] & mask[1:-1, 2:]) if min(mask.shape) >= 3 else None
    edge = 1 - (interior.sum()/mask.sum() if interior is not None else 0)
    tiles = []
    for ys in np.array_split(np.arange(height), min(16, height)):
        for xs in np.array_split(np.arange(width), min(16, width)):
            value = mask[ys[0]:ys[-1]+1, xs[0]:xs[-1]+1].mean()
            if value > 0:
                tiles.append(value)
    rows = np.flatnonzero(mask.sum(axis=1) >= max(1, round(width*.001)))
    bands = np.split(rows, np.flatnonzero(np.diff(rows) > max(2, height//700))+1) if len(rows) else []
    residuals, slopes = [], []
    for band in bands:
        if not len(band):
            continue
        top, bottom = int(band[0]), int(band[-1])+1
        xs, bases = [], []
        for chunk in np.array_split(np.arange(width), min(16, width)):
            yy, _ = np.nonzero(mask[top:bottom, chunk[0]:chunk[-1]+1])
            if len(yy) >= 3:
                xs.append(float(chunk.mean()))
                bases.append(top+float(np.percentile(yy, 85)))
        if len(xs) >= 3:
            slope, offset = np.polyfit(xs, bases, 1)
            residuals.append(float(np.sqrt(np.mean((np.array(bases)-(slope*np.array(xs)+offset))**2))))
            slopes.append(abs(math.degrees(math.atan(slope))))
    result.update(ink_fraction=round(float(mask.mean()), 5), ink_darkness_p10=round(float(p10), 2),
                  ink_darkness_p50=round(float(p50), 2), ink_darkness_p90=round(float(p90), 2),
                  edge_fraction=round(float(edge), 4),
                  occupied_tile_density_cv=round(float(np.std(tiles)/np.mean(tiles)), 4) if tiles else 0,
                  line_count=len(bands),
                  median_baseline_residual_px=round(float(np.median(residuals)), 3) if residuals else 0,
                  median_abs_slope_deg=round(float(np.median(slopes)), 3) if slopes else 0)
    return result


def scan_pdf(images):
    """Build a raster PDF from the same textured pages exported as PNG."""
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas
    from .handwriting import PAGE_H, PAGE_W

    output = io.BytesIO()
    pdf = canvas.Canvas(output, pagesize=(PAGE_W, PAGE_H), pageCompression=1)
    for image in images:
        pdf.drawImage(ImageReader(image), 0, 0, width=PAGE_W, height=PAGE_H)
        pdf.showPage()
    pdf.save()
    return output.getvalue()
