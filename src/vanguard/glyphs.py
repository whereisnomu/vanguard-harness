"""Convert isolated handwriting images to a reusable SVG glyph bank."""

import html
import json
import math
import tempfile
from pathlib import Path

from .handwriting import _number


def _contours(pixels):
    """Trace the boundaries of filled pixels, including holes."""
    edges = {}

    def edge(a, b):
        edges.setdefault(a, []).append(b)

    for x, y in pixels:
        if (x, y - 1) not in pixels:
            edge((x, y), (x + 1, y))
        if (x + 1, y) not in pixels:
            edge((x + 1, y), (x + 1, y + 1))
        if (x, y + 1) not in pixels:
            edge((x + 1, y + 1), (x, y + 1))
        if (x - 1, y) not in pixels:
            edge((x, y + 1), (x, y))
    directions = {(1, 0): 0, (0, 1): 1, (-1, 0): 2, (0, -1): 3}
    contours = []
    while edges:
        start = next(iter(edges))
        current, previous = start, None
        points = []
        while True:
            points.append(current)
            choices = edges[current]
            if previous is None:
                following = choices[0]
            else:
                direction = directions[(current[0] - previous[0], current[1] - previous[1])]

                def priority(point):
                    delta = (point[0] - current[0], point[1] - current[1])
                    turn = (directions[delta] - direction) % 4
                    return {1: 0, 0: 1, 3: 2, 2: 3}[turn]

                following = min(choices, key=priority)
            choices.remove(following)
            if not choices:
                del edges[current]
            previous, current = current, following
            if current == start:
                break
        if len(points) >= 4:
            # Remove points along straight runs.
            corners = []
            for i, point in enumerate(points):
                before, after = points[i - 1], points[(i + 1) % len(points)]
                if (point[0] - before[0]) * (after[1] - point[1]) != (
                        point[1] - before[1]) * (after[0] - point[0]):
                    corners.append(point)
            if len(corners) >= 3:
                contours.append(corners)
    return contours


def _simplify_contour(points, tolerance=.65):
    """Reduce pixel stair steps without discarding the closed contour."""
    if len(points) < 9:
        return points

    def reduce(line):
        kept = {0, len(line)-1}
        pending = [(0, len(line)-1)]
        while pending:
            start, end = pending.pop()
            if end-start <= 1:
                continue
            a, b = line[start], line[end]
            dx, dy = b[0]-a[0], b[1]-a[1]
            length = dx*dx+dy*dy
            def distance(i):
                p = line[i]
                t = max(0, min(1, ((p[0]-a[0])*dx+(p[1]-a[1])*dy)/length)) if length else 0
                return math.hypot(p[0]-a[0]-t*dx, p[1]-a[1]-t*dy)
            index = max(range(start+1, end), key=distance)
            if distance(index) > tolerance:
                kept.add(index)
                pending.extend(((start, index), (index, end)))
        return [line[i] for i in sorted(kept)]

    middle = max(range(1, len(points)), key=lambda i: math.dist(points[0], points[i]))
    result = reduce(points[:middle+1])[:-1]+reduce(points[middle:]+points[:1])[:-1]
    return result if len(result) >= 3 else points


def _trace(image_path, height, descent, threshold, connected=False, thin=0, preserve=False,
           max_width=400):
    try:
        from PIL import Image, ImageFilter, ImageOps
    except ImportError as exc:
        raise ValueError("install the handwriting extra to trace images") from exc
    if image_path.stat().st_size > 20 * 1024 * 1024:
        raise ValueError("glyph image exceeds 20 MiB")
    with Image.open(image_path) as source:
        if source.width * source.height > 25_000_000:
            raise ValueError("glyph image exceeds 25 megapixels")
        gray = ImageOps.grayscale(source)
        gray.thumbnail((1600, 800), Image.Resampling.LANCZOS)
        mask = gray.point(lambda v: 255 if v < threshold else 0).filter(ImageFilter.MedianFilter(3))
        # Remove isolated scan specks before measuring the glyph.
        pending = {(i % mask.width, i // mask.width)
                   for i, value in enumerate(mask.tobytes()) if value}
        clean = Image.new("L", mask.size)
        ink = clean.load()
        largest = []
        while pending:
            component = [pending.pop()]
            queue = component.copy()
            while queue:
                x, y = queue.pop()
                for neighbor in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                    if neighbor in pending:
                        pending.remove(neighbor)
                        component.append(neighbor)
                        queue.append(neighbor)
            if connected and len(component) > len(largest):
                largest = component
            if not connected and len(component) >= 8:
                for point in component:
                    ink[point] = 255
        for point in largest:
            ink[point] = 255
        mask = clean
        bounds = mask.getbbox()
        if not bounds:
            raise ValueError(f"no dark strokes found in {image_path.name}")
        mask = mask.crop(bounds)
        if thin and not preserve:
            mask = ImageOps.expand(mask, border=thin+1).filter(ImageFilter.MinFilter(2*thin+1))
            if not mask.getbbox():
                raise ValueError("thinning removed the whole sample")
            mask = mask.crop(mask.getbbox())
        mask.thumbnail((600, 240), Image.Resampling.LANCZOS)
        pixels = {(x, y) for y in range(mask.height) for x in range(mask.width)
                  if mask.getpixel((x, y)) >= 128}
        use_thinning = False
        if thin and preserve and pixels:
            eroded = mask.filter(ImageFilter.MinFilter(3))
            thick_area = sum(eroded.histogram()[128:])
            use_thinning = thick_area / len(pixels) > .52
        if use_thinning:
            from .ink_thinning import thin_pixels
            pixels = thin_pixels(pixels, thin)
            # Smooth the traced boundary at the working resolution.
            data = bytearray(mask.width * mask.height)
            for x, y in pixels:
                data[y*mask.width+x] = 255
            smooth = Image.frombytes("L", mask.size, bytes(data)).filter(ImageFilter.GaussianBlur(.8))
            pixels = {(x, y) for y in range(mask.height) for x in range(mask.width)
                      if smooth.getpixel((x, y)) >= 90}
        if not pixels:
            raise ValueError(f"no usable strokes found in {image_path.name}")
        scale = height / mask.height
        width = mask.width * scale
        if width + 8 > max_width:
            raise ValueError("glyph is too wide for the SVG bank")
        paths = []
        for contour in _contours(pixels):
            if use_thinning:
                contour = _simplify_contour(contour)
            points = [(4 + x * scale, 75 + descent - height + y * scale) for x, y in contour]
            # Quadratic curves soften the pixel edges while preserving the original contours.
            if len(points) < 6:
                paths.append("M" + " L".join(f"{x:.2f} {y:.2f}" for x, y in points) + " Z")
                continue
            mids = [((p[0] + points[(i + 1) % len(points)][0]) / 2,
                     (p[1] + points[(i + 1) % len(points)][1]) / 2)
                    for i, p in enumerate(points)]
            path = [f"M{mids[-1][0]:.2f} {mids[-1][1]:.2f}"]
            for point, mid in zip(points, mids, strict=True):
                path.append(f"Q{point[0]:.2f} {point[1]:.2f} {mid[0]:.2f} {mid[1]:.2f}")
            paths.append(" ".join(path) + " Z")
    return " ".join(paths), math.ceil(width + 8)


def build_bank(manifest_path, output_path, threshold=150, scan=None):
    manifest_path = Path(manifest_path).resolve()
    if manifest_path.stat().st_size > 1024 * 1024:
        raise ValueError("glyph manifest exceeds 1 MiB")
    threshold = int(_number(threshold, "threshold", 1, 254))
    manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    entries = manifest.get("glyphs") if isinstance(manifest, dict) else None
    if not isinstance(entries, list) or not 1 <= len(entries) <= 500:
        raise ValueError("manifest must contain 1..500 glyphs")
    origin = manifest.get("origin")
    if origin not in (None, "imagegen-synthetic"):
        raise ValueError("unsupported glyph origin")
    if scan:
        from .ink_sheet import scan_regions
        with tempfile.TemporaryDirectory() as tmp:
            scan_regions(scan, manifest, entries, Path(tmp))
            return _bank(entries, Path(tmp), output_path, threshold, origin)
    return _bank(entries, manifest_path.parent, output_path, threshold, origin)


def _bank(entries, directory, output_path, threshold, origin=None):
    marker = f' data-origin="{origin}"' if origin else ""
    lines = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"{marker}>', "<defs>"]
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("each glyph must be an object")
        text = entry.get("text")
        image = entry.get("image")
        phrase = entry.get("phrase") is True
        valid_phrase = (isinstance(text, str) and 2 <= len(text.split(" ")) <= 3
                        and all(word.isalpha() for word in text.split(" ")))
        if phrase and (not valid_phrase or len(text) > 48):
            raise ValueError("A phrase must contain 2..3 words and at most 48 characters")
        if not phrase and (not isinstance(text, str) or not 1 <= len(text) <= 16
                           or any(c.isspace() for c in text)):
            raise ValueError("glyph text must contain 1..16 nonspace characters")
        if not isinstance(image, str) or not image:
            raise ValueError("glyph image must be a relative path")
        image_path = (directory / image).resolve()
        if not image_path.is_relative_to(directory):
            raise ValueError("glyph images must be inside the manifest directory")
        height = _number(entry.get("height", 55), "height", 10, 140 if phrase else 70)
        descent = _number(entry.get("descent", 0), "descent", 0, min(height, 60 if phrase else 25))
        try:
            thin = int(_number(entry.get("thin", 0), "thin", 0, 3))
            d, advance = _trace(image_path, height, descent, threshold,
                                entry.get("connected") is True, thin,
                                entry.get("preserve_joins") is True, 1200 if phrase else 400)
        except ValueError as exc:
            raise ValueError(f"{text!r}: {exc}") from exc
        if len(d) > (300000 if phrase else 100000):
            raise ValueError(f"Too many contours for {text!r}, clean the crop")
        if not d:
            raise ValueError(f"no contours found in {image_path.name}")
        marker = ' data-phrase="true"' if phrase else ''
        lines.append(f'<symbol data-text="{html.escape(text, quote=True)}"{marker} viewBox="0 0 100 100" '
                     f'data-advance="{advance}" data-baseline="75"><path d="{d}"/></symbol>')
    lines.extend(["</defs>", "</svg>"])
    destination = Path(output_path).expanduser().resolve()
    with destination.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write("\n".join(lines) + "\n")
    return str(destination)
