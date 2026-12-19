"""Local raster handling and fiducial rectification for guided worksheets."""

from hashlib import sha256
from io import BytesIO
from itertools import product
import math
from pathlib import Path
import statistics
import warnings

from .geometry import perspective_coefficients
from .layout import HEIGHT, MARKS, WIDTH

MAX_BYTES = 25 * 1024 * 1024
MAX_PIXELS = 40_000_000
SCALE = 2


def local_path(value):
    text = str(value)
    if "://" in text or text.startswith(("//", "\\\\")):
        raise ValueError("Only explicit local paths are supported")
    return Path(value).expanduser().absolute()


def read_scan(path):
    """Decode an explicitly selected local raster with bounded size."""
    from PIL import Image, ImageOps

    path = local_path(path)
    if not path.is_file() or path.stat().st_size > MAX_BYTES:
        raise ValueError("Expected an existing image up to 25 MiB")
    data = path.read_bytes()
    if len(data) > MAX_BYTES:
        raise ValueError("Image exceeds 25 MiB")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(data)) as image:
                if image.format not in ("PNG", "JPEG", "WEBP") or image.width * image.height > MAX_PIXELS:
                    raise ValueError("Expected PNG, JPEG or WebP up to 40 megapixels")
                if min(image.size) < 100:
                    raise ValueError("Image is too small")
                gray = ImageOps.exif_transpose(image).convert("L")
    except (OSError, Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise ValueError("Could not decode the selected raster") from exc
    return gray, sha256(data).hexdigest()


def normalized(gray):
    from PIL import ImageFilter, ImageMath

    radius = max(12, min(gray.size) / 35)
    background = gray.filter(ImageFilter.GaussianBlur(radius))
    return ImageMath.lambda_eval(
        lambda a: a["gray"] * 255 / (a["bg"] + 1), gray=gray.convert("I"), bg=background.convert("I")
    ).convert("L")


def detect_marks(gray):
    """Find the four asymmetric squares, returning canonical TL/TR/BR/BL order."""
    from PIL import Image

    small = gray.copy()
    small.thumbnail((1000, 1400), Image.Resampling.LANCZOS)
    small = normalized(small)
    width, height = small.size
    pixels = small.point(lambda v: 1 if v < 115 else 0).tobytes()
    corner_sets = []
    for cx, cy in ((0, 0), (1, 0), (1, 1), (0, 1)):
        x0, x1 = (0, int(width * 0.32)) if cx == 0 else (int(width * 0.68), width)
        y0, y1 = (0, int(height * 0.28)) if cy == 0 else (int(height * 0.72), height)
        pending = {(x, y) for y in range(y0, y1) for x in range(x0, x1) if pixels[y * width + x]}
        options = []
        while pending:
            first = pending.pop()
            stack, component = [first], [first]
            while stack:
                x, y = stack.pop()
                for neighbor in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                    if neighbor in pending:
                        pending.remove(neighbor)
                        stack.append(neighbor)
                        component.append(neighbor)
            if len(component) < 12:
                continue
            xs, ys = zip(*component)
            left, right, top, bottom = min(xs), max(xs) + 1, min(ys), max(ys) + 1
            w, h = right - left, bottom - top
            fill = len(component) / (w * h)
            if not (
                min(w, h) >= 3
                and max(w, h) < min(width, height) * 0.09
                and 0.52 < w / h < 1.9
                and fill >= 0.68
            ):
                continue
            x, y = (left + right - 1) / 2, (top + bottom - 1) / 2
            distance = math.hypot((x - cx * width) / width, (y - cy * height) / height)
            options.append((distance, x, y, math.sqrt(w * h)))
        if not options:
            raise ValueError("Cannot find all four marks. Supply ordered marker centers with --corners")
        corner_sets.append(sorted(options)[:4])
    possibilities = []
    for choice in product(*corner_sets):
        for shift in range(4):
            ordered = choice[shift:] + choice[:shift]
            ratios = [p[3] / mark[2] for p, mark in zip(ordered, MARKS)]
            center = statistics.median(ratios)
            mismatch = sum(abs(math.log(r / center)) for r in ratios)
            distance = sum(p[0] for p in choice)
            # Reject near-collinear or very small quadrilaterals via their area.
            coords = [(p[1], p[2]) for p in ordered]
            area = (
                abs(
                    sum(
                        coords[i][0] * coords[(i + 1) % 4][1] - coords[(i + 1) % 4][0] * coords[i][1]
                        for i in range(4)
                    )
                )
                / 2
            )
            if area > 0.32 * width * height:
                possibilities.append((mismatch + 0.3 * distance, coords, mismatch))
    if not possibilities:
        raise ValueError("Fiducial geometry is too small or ambiguous; supply --corners")
    possibilities.sort(key=lambda item: item[0])
    score, coords, mismatch = possibilities[0]
    if mismatch > 1.8:
        raise ValueError("Fiducial sizes are inconsistent; supply --corners")
    # Distinct orientations with similar scores need an explicit human choice.
    if any(
        abs(other - score) < 0.12 and math.dist(coords[0], xy[0]) > min(width, height) * 0.2
        for other, xy, _ in possibilities[1:]
    ):
        raise ValueError("Page orientation is ambiguous; supply --corners")
    sx, sy = gray.width / width, gray.height / height
    return [(x * sx, y * sy) for x, y in coords]


def rectify(gray, corners=None):
    """Rectify marker centers in canonical order to a fixed two-pixel scale."""
    from PIL import Image

    corners = detect_marks(gray) if corners is None else corners
    if any(not (0 <= x < gray.width and 0 <= y < gray.height) for x, y in corners):
        raise ValueError("Marker centers must lie inside the image")
    out = [(x * SCALE, y * SCALE) for x, y, _ in MARKS]
    coeff = perspective_coefficients(out, corners)
    image = normalized(gray).transform(
        (WIDTH * SCALE, HEIGHT * SCALE), Image.Transform.PERSPECTIVE, coeff, Image.Resampling.BICUBIC
    )
    return image, corners


def crop_candidate(image, cell, page, threshold=150):
    from .features import measure_mask

    x, y, r, b = cell["box"]
    box = tuple(round(v * SCALE) for v in (x, y, r, b))
    crop = image.crop(box)
    mask_image = crop.point(lambda v: 0 if v < threshold else 255)
    raw = mask_image.tobytes()
    width = mask_image.width
    mask = [bytes(1 if v == 0 else 0 for v in raw[i : i + width]) for i in range(0, len(raw), width)]
    baseline = (cell["baseline"] - y) * SCALE
    xheight = cell["x_height"] * SCALE
    features = measure_mask(mask, baseline=baseline, x_height=xheight)
    return {
        "id": cell["id"],
        "text": cell["text"],
        "page": page,
        "box": cell["box"],
        "baseline": baseline,
        "x_height": xheight,
        "features": features,
        "flags": features["flags"],
        "mask": mask,
        "image": crop,
    }
