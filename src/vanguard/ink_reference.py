"""Compare licensed reference outlines with observed handwriting locally."""

from functools import lru_cache


@lru_cache(maxsize=2048)
def outline_bounds(paths):
    from fontTools.pens.boundsPen import BoundsPen
    from fontTools.svgLib.path import parse_path

    pen = BoundsPen(None)
    for path in paths:
        parse_path(path, pen)
    return pen.bounds


def font_outline(font, char):
    from fontTools.pens.svgPathPen import SVGPathPen
    from fontTools.pens.transformPen import TransformPen

    cmap = font.getBestCmap()
    name = cmap.get(ord(char))
    if name is None:
        return None
    glyphs = font.getGlyphSet()
    pen = SVGPathPen(glyphs)
    glyphs[name].draw(TransformPen(pen, (1, 0, 0, -1, 0, 0)))
    path = pen.getCommands()
    return path if path and outline_bounds((path,)) else None


@lru_cache(maxsize=2048)
def outline_mask(paths):
    """Rasterize paths at equal height for shape comparison."""
    from fontTools.pens.basePen import BasePen
    from fontTools.svgLib.path import parse_path
    from matplotlib.backends.backend_agg import RendererAgg
    from matplotlib.path import Path
    from matplotlib.transforms import Affine2D
    from PIL import Image

    bounds = outline_bounds(paths)
    if not bounds:
        return None
    left, top, right, bottom = bounds
    if right <= left or bottom <= top:
        return None
    scale = min(72/(bottom-top), 84/(right-left))
    transform = Affine2D().scale(scale, -scale).translate(
        48-scale*(left+right)/2, 48+scale*(top+bottom)/2)

    class MaskPen(BasePen):
        def __init__(self):
            super().__init__(None)
            self.points, self.codes = [], []

        def add(self, point, code):
            self.points.append(point)
            self.codes.append(code)

        def _moveTo(self, point):
            self.add(point, Path.MOVETO)

        def _lineTo(self, point):
            self.add(point, Path.LINETO)

        def _qCurveToOne(self, control, end):
            self.add(control, Path.CURVE3)
            self.add(end, Path.CURVE3)

        def _curveToOne(self, first, second, end):
            self.add(first, Path.CURVE4)
            self.add(second, Path.CURVE4)
            self.add(end, Path.CURVE4)

        def _closePath(self):
            self.add((0, 0), Path.CLOSEPOLY)

        def _endPath(self):
            pass

    renderer = RendererAgg(96, 96, 72)
    renderer.clear()
    gc = renderer.new_gc()
    gc.set_linewidth(0)
    gc.set_foreground((0, 0, 0, 0))
    for path in paths:
        pen = MaskPen()
        parse_path(path, pen)
        if pen.points:
            renderer.draw_path(gc, Path(pen.points, pen.codes), transform, (0, 0, 0, 1))
    gc.restore()
    return Image.frombytes("RGBA", (96, 96), bytes(renderer.buffer_rgba())).getchannel("A")


def shape_distance(first, second):
    """Symmetric mean distance between normalized outline boundaries, in pixels."""
    import numpy as np
    from PIL import ImageChops, ImageFilter

    if first is None or second is None:
        return float("inf")

    def boundary(mask):
        mask = mask.point(lambda v: 255 if v >= 128 else 0)
        edge = ImageChops.subtract(mask, mask.filter(ImageFilter.MinFilter(3)))
        return np.argwhere(np.asarray(edge) > 0)

    a, b = boundary(first), boundary(second)
    if not len(a) or not len(b):
        return float("inf")
    distances = ((a[:, None, :]-b[None, :, :])**2).sum(axis=2)
    return float((np.sqrt(distances.min(axis=0)).mean()
                  + np.sqrt(distances.min(axis=1)).mean())/2)


def fitted_outline(path, target_paths, advance):
    """Fit a reference outline to the observed letter's bounds."""
    from fontTools.pens.svgPathPen import SVGPathPen
    from fontTools.pens.transformPen import TransformPen
    from fontTools.svgLib.path import parse_path

    source = outline_bounds((path,))
    target = outline_bounds(tuple(target_paths))
    if not source or not target:
        return None
    x0, y0, x1, y1 = source
    a, b, c, d = target
    if x1 <= x0 or y1 <= y0 or c <= a or d <= b:
        return None
    sy = (d-b)/(y1-y0)
    sx = min(sy*1.12, max(sy*.88, (c-a)/(x1-x0)))
    sx = min(sx, (advance-1-a)/(x1-x0))
    if sx <= 0:
        return None
    pen = SVGPathPen(None, ntos=lambda n: f"{n:.2f}".rstrip("0").rstrip(".") or "0")
    parse_path(path, TransformPen(pen, (sx, 0, 0, sy, a-sx*x0, b-sy*y0)))
    return pen.getCommands()


def build_reference(bank_path, manifest, output, extra=(), max_distance=3.5):
    """Build a locally fitted supplement from explicitly licensed font outlines."""
    import gzip
    import hashlib
    import html
    import io
    import json
    import statistics
    from pathlib import Path
    from urllib.parse import urlparse

    from fontTools.ttLib import TTFont
    from .handwriting import MAX_BANK_BYTES, MAX_SVGZ_EXPANDED_BYTES, load_glyphs

    destination, manifest = Path(output), Path(manifest).resolve()
    if destination.suffix.lower() != ".svgz":
        raise ValueError("reference output must use .svgz")
    if destination.exists():
        raise FileExistsError(destination)
    if not 0 < max_distance <= 12:
        raise ValueError("max distance must be in (0, 12]")
    if manifest.stat().st_size > 256*1024:
        raise ValueError("reference manifest exceeds 256 KiB")
    entries = json.loads(manifest.read_text("utf-8-sig")).get("fonts", [])
    if not 1 <= len(entries) <= 8:
        raise ValueError("expected 1..8 licensed fonts")
    bank = load_glyphs(bank_path, extra)
    letters = {k: v[:6] for k, v in bank.items()
               if len(k) == 1 and ("а" <= k.lower() <= "я" or k.lower() == "ё")}
    sources, fonts = [], []
    try:
        for entry in entries:
            font_path = (manifest.parent/entry["font"]).resolve()
            license_path = (manifest.parent/entry["license"]).resolve()
            url = entry["url"]
            if urlparse(url).scheme != "https" or not urlparse(url).netloc:
                raise ValueError("reference source requires an HTTPS URL")
            if font_path.stat().st_size > 10*1024*1024 or license_path.stat().st_size > 128*1024:
                raise ValueError("reference font or license exceeds size limit")
            license_text = license_path.read_text("utf-8-sig")
            if "SIL OPEN FONT LICENSE" not in license_text.upper() or "COPYRIGHT" not in license_text.upper():
                raise ValueError("reference font requires its SIL Open Font License and copyright")
            sources.append(dict(url=url, sha256=hashlib.sha256(font_path.read_bytes()).hexdigest(),
                                license=license_text))
            fonts.append(TTFont(font_path))
        selected = []
        for char, options in sorted(letters.items()):
            masks = [(option, outline_mask(tuple(option[0]))) for option in options]
            candidates = []
            for index, font in enumerate(fonts):
                outline = font_outline(font, char)
                if not outline:
                    continue
                mask = outline_mask((outline,))
                distances = [shape_distance(original, mask) for _, original in masks]
                median = statistics.median(distances)
                best = min(range(len(distances)), key=lambda i: abs(distances[i]-median))
                candidates.append((median, index, outline, masks[best][0]))
            if not candidates:
                continue
            distance, index, outline, (paths, advance, baseline) = min(candidates, key=lambda x: x[0])
            if distance > max_distance:
                continue
            fitted = fitted_outline(outline, paths, advance)
            if fitted:
                selected.append((char, fitted, advance, baseline, index, round(distance, 3)))
        if not selected:
            raise ValueError("no reference letters met the distance threshold")
        metadata = dict(method="normalized boundary distance, median of up to six observed forms",
                        threshold=max_distance, sources=sources,
                        distances={char: distance for char, _, _, _, _, distance in selected})
        encoded = html.escape(json.dumps(metadata, ensure_ascii=False))
        pieces = ['<svg xmlns="http://www.w3.org/2000/svg" data-origin="licensed-reference">',
                  "<metadata>"+encoded+"</metadata><defs>"]
        for char, path, advance, baseline, index, distance in selected:
            pieces.append(f'<symbol data-text="{html.escape(char, quote=True)}" '
                          f'data-origin="licensed-reference" data-reference="{index}" '
                          f'data-distance="{distance}" data-advance="{advance}" data-baseline="{baseline}">'
                          f'<path d="{path}"/></symbol>')
        pieces.append("</defs></svg>")
        data = "".join(pieces).encode("utf-8")
        if len(data) > MAX_SVGZ_EXPANDED_BYTES:
            raise ValueError("reference bank exceeds expanded size limit")
        buffer = io.BytesIO()
        with gzip.GzipFile(filename="", fileobj=buffer, mode="wb", mtime=0) as stream:
            stream.write(data)
        compressed = buffer.getvalue()
        if len(compressed) > MAX_BANK_BYTES:
            raise ValueError("reference bank exceeds compressed size limit")
        with destination.open("xb") as stream:
            stream.write(compressed)
        return dict(letters=len(selected), distances=metadata["distances"],
                    sources=len(sources), output=str(destination.resolve()))
    finally:
        for font in fonts:
            font.close()


def add_references(bank, paths):
    """Append licensed supplements and return the index where each begins."""
    from .handwriting import load_glyphs

    starts = {}
    for path in paths:
        for char, options in load_glyphs(path).items():
            if len(char) != 1 or not ("а" <= char.lower() <= "я" or char.lower() == "ё"):
                raise ValueError("reference banks may only contain Cyrillic letters")
            starts.setdefault(char, len(bank.get(char, [])))
            bank.setdefault(char, []).extend(options)
    return starts
