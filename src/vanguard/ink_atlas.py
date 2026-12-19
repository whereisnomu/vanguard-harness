"""Build a labeled vector atlas from generated handwriting specimen sheets.

The sheet labels and writing modes are hypotheses supplied by the manifest.
Raster measurements describe visible marks and cannot recover physical pressure
or a writer's psychological state.
"""

import gzip
import hashlib
import html
import json
import math
import random
import xml.etree.ElementTree as ET
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

from .handwriting import MAX_SVGZ_EXPANDED_BYTES, load_glyphs

KINDS = ("letters", "pairs", "words", "phrases")


def _cuts(projection, count):
    """Find whitespace near evenly spaced expected cell boundaries."""
    import numpy as np

    size = len(projection)
    if not 1 <= count <= 20 or size < count*12:
        raise ValueError("Invalid atlas grid")
    smooth = np.convolve(projection, np.ones(7)/7, mode="same")
    cuts = [0]
    stride = size/count
    for i in range(1, count):
        center = i*stride
        lo = max(cuts[-1]+8, int(center-.30*stride))
        hi = min(size-8, int(center+.30*stride))
        if hi <= lo:
            raise ValueError("Atlas cells overlap")
        cuts.append(min(range(lo, hi+1), key=lambda x: smooth[x]+abs(x-center)/stride*2))
    return [*cuts, size]


def _slant(mask):
    """Projection-profile slant proxy in degrees, positive for a right lean."""
    import numpy as np

    ys, xs = np.nonzero(mask)
    if len(xs) < 20 or len(set(ys)) < 4:
        return 0.0
    if len(xs) > 16000:
        sample = np.linspace(0, len(xs)-1, 16000, dtype=int)
        xs, ys = xs[sample], ys[sample]
    xs, ys = xs-xs.min(), ys-ys.max()
    pad = int(abs(ys.min())*.65)+3
    scores = []
    for angle in range(-30, 31, 3):
        shifted = np.rint(xs+ys*math.tan(math.radians(angle))).astype(int)+pad
        hist = np.bincount(shifted)
        scores.append((int(hist @ hist), -abs(angle), angle))
    return float(max(scores)[2])


def _features(mask, gray):
    import numpy as np

    ys, xs = np.nonzero(mask)
    if not len(xs):
        raise ValueError("Empty atlas cell")
    padded = np.pad(mask, 1)
    interior = (mask & padded[:-2, 1:-1] & padded[2:, 1:-1]
                & padded[1:-1, :-2] & padded[1:-1, 2:])
    edge = 1-float(interior.sum())/len(xs)
    return {"width_px": int(xs.max()-xs.min()+1), "height_px": int(ys.max()-ys.min()+1),
            "ink_pixels": len(xs), "slant_proxy_deg": _slant(mask),
            "darkness_median": round(float(np.median(255-gray[mask])), 2),
            "edge_fraction": round(edge, 4), "stroke_width_proxy_px": round(2/max(edge, .01), 3)}


def _clean(mask):
    """Remove isolated specks while keeping dots and accents."""
    import numpy as np

    ys, xs = np.nonzero(mask)
    pending = set(zip(xs.tolist(), ys.tolist(), strict=True))
    components = []
    while pending:
        queue = [pending.pop()]
        component = queue.copy()
        while queue:
            x, y = queue.pop()
            for point in ((x-1, y), (x+1, y), (x, y-1), (x, y+1)):
                if point in pending:
                    pending.remove(point)
                    queue.append(point)
                    component.append(point)
        components.append(component)
    if not components:
        return mask
    minimum = max(6, max(map(len, components))*.003)
    result = np.zeros_like(mask)
    for component in components:
        if len(component) >= minimum:
            xx, yy = zip(*component, strict=True)
            result[list(yy), list(xx)] = True
    return result


def _vector(mask, key):
    import numpy as np
    from .glyphs import _contours, _simplify_contour

    ys, xs = np.nonzero(mask)
    x0, y0, x1, y1 = int(xs.min()), int(ys.min()), int(xs.max()+1), int(ys.max()+1)
    pixels = {(int(x)-x0, int(y)-y0) for x, y in zip(xs, ys, strict=True)}
    # Descenders are anchored below the shared baseline.
    descent = 14 if any(c in "руфцщзд" for c in key) else 0
    height = 48+descent
    max_width = 1180 if " " in key else 388
    scale = min(height/(y1-y0), max_width/max(1, x1-x0))
    advance = max(10, math.ceil((x1-x0)*scale+8))
    paths = []
    for contour in _contours(pixels):
        contour = _simplify_contour(contour, 1.25)
        points = [(4+x*scale, 75+descent-(y1-y0)*scale+y*scale) for x, y in contour]
        if len(points) < 3:
            continue
        mids = [((p[0]+points[(i+1) % len(points)][0])/2,
                 (p[1]+points[(i+1) % len(points)][1])/2) for i, p in enumerate(points)]
        parts = [f"M{mids[-1][0]:.2f} {mids[-1][1]:.2f}"]
        parts.extend(f"Q{p[0]:.2f} {p[1]:.2f} {m[0]:.2f} {m[1]:.2f}"
                     for p, m in zip(points, mids, strict=True))
        paths.append(" ".join(parts)+" Z")
    if not paths:
        raise ValueError("Atlas cell has no vector contours")
    return " ".join(paths), advance


def _read_sources(manifest):
    import numpy as np
    from PIL import Image, ImageFilter

    if manifest.stat().st_size > 1024*1024:
        raise ValueError("Atlas manifest exceeds 1 MiB")
    data = json.loads(manifest.read_text(encoding="utf-8-sig"))
    sheets = data.get("sheets") if isinstance(data, dict) else None
    if not isinstance(data, dict) or data.get("version") != 1 or data.get("origin") != "imagegen":
        raise ValueError("Expected version 1 imagegen atlas manifest")
    if not isinstance(sheets, list) or not 1 <= len(sheets) <= 64:
        raise ValueError("Expected 1..64 atlas sheets")
    records, groups = [], {kind: {} for kind in KINDS}
    for sheet_no, sheet in enumerate(sheets):
        if not isinstance(sheet, dict):
            raise ValueError("Atlas sheets must be objects")
        kind, mode, rows = sheet.get("kind"), sheet.get("mode"), sheet.get("rows")
        if kind not in KINDS or mode not in ("cursive", "print", "slant", "neutral", "focused", "rushed"):
            raise ValueError("Invalid atlas kind or mode")
        if not isinstance(rows, list) or not 1 <= len(rows) <= 20 or not rows[0]:
            raise ValueError("Invalid atlas rows")
        cols = len(rows[0])
        if any(not isinstance(row, list) or len(row) != cols for row in rows):
            raise ValueError("Atlas rows must be rectangular")
        excluded = sheet.get("exclude", [])
        if (not isinstance(excluded, list) or any(not isinstance(cell, list) or len(cell) != 2
                or any(type(v) is not int for v in cell)
                or not (1 <= cell[0] <= len(rows) and 1 <= cell[1] <= cols) for cell in excluded)):
            raise ValueError("Atlas exclusions must be 1-based row and column pairs")
        excluded = {tuple(cell) for cell in excluded}
        image_path = sheet.get("image")
        if not isinstance(image_path, str) or not image_path or Path(image_path).is_absolute():
            raise ValueError("Atlas image must be a relative path")
        source = (manifest.parent / image_path).resolve()
        if not source.is_relative_to(manifest.parent):
            raise ValueError("Atlas images must be inside the manifest directory")
        if source.stat().st_size > 50*1024*1024:
            raise ValueError("Atlas image exceeds 50 MiB")
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        with Image.open(source) as image:
            if image.width*image.height > 25_000_000:
                raise ValueError("Atlas image exceeds 25 megapixels")
            gray = np.asarray(image.convert("L").filter(ImageFilter.MedianFilter(3)))
        mask = gray < 155
        yc = _cuts(mask.sum(axis=1), len(rows))
        for r, row in enumerate(rows):
            strip = mask[yc[r]:yc[r+1]]
            xc = _cuts(strip.sum(axis=0), cols)
            for c, key in enumerate(row):
                length = len(key) if isinstance(key, str) else 0
                phrase = (isinstance(key, str) and 2 <= len(key.split(" ")) <= 3
                          and length <= 48 and all(word.isalpha() for word in key.split(" ")))
                if (not isinstance(key, str) or not key
                        or (not phrase if kind == "phrases" else not key.isalpha() or length > 16)
                        or kind == "letters" and length != 1 or kind == "pairs" and length != 2):
                    raise ValueError("Invalid atlas label")
                if (r+1, c+1) in excluded:
                    continue
                cell = _clean(strip[:, xc[c]:xc[c+1]])
                if int(cell.sum()) < 20:
                    continue
                metrics = _features(cell, gray[yc[r]:yc[r+1], xc[c]:xc[c+1]])
                path, advance = _vector(cell, key)
                ident = f"{sheet_no+1:02d}-{r+1:02d}-{c+1:02d}"
                record = dict(id=ident, key=key, kind=kind, mode=mode, sheet_sha256=digest,
                              box=[xc[c], yc[r], xc[c+1], yc[r+1]], metrics=metrics)
                records.append(record)
                groups[kind].setdefault(key, []).append((record, path, advance))
    return records, groups


def _variant(base, target, care, weight, rng):
    from fontTools.pens.svgPathPen import SVGPathPen
    from fontTools.pens.transformPen import TransformPen
    from fontTools.svgLib.path import parse_path
    from .ink_flow import pressure_outline, vary_outline

    record, path, advance = base
    original = record["metrics"]["slant_proxy_deg"]
    shear = math.tan(math.radians(target))-math.tan(math.radians(original))
    sx, sy = rng.uniform(.96, 1.04), rng.uniform(.97, 1.03)
    pen = SVGPathPen(None, ntos=lambda n: f"{n:.2f}".rstrip("0").rstrip(".") or "0")
    # Preserve the baseline while adjusting the lean of the complete specimen.
    parse_path(path, TransformPen(pen, (sx, 0, -shear, sy, shear*75, 75*(1-sy))))
    phase = round(rng.uniform(0, math.tau), 2)
    path = vary_outline(pen.getCommands(), advance, 75, phase, .4+1.5*(1-care))
    path = pressure_outline(path, phase, weight)
    # Keep the outline inside the bank's horizontal advance after shear.
    from .ink_proportions import _bounds
    bounds = _bounds(path)
    if not bounds:
        raise ValueError("Empty generated outline")
    left, _, right, _ = bounds
    shift = max(0, 3-left)
    limit = 1200 if record["kind"] == "phrases" else 400
    if right-left > limit-10:
        scale = (limit-10)/(right-left)
        pen = SVGPathPen(None, ntos=lambda n: f"{n:.2f}".rstrip("0").rstrip(".") or "0")
        parse_path(path, TransformPen(pen, (scale, 0, 0, 1, 3-scale*left, 0)))
        path = pen.getCommands()
        advance = limit-2
    elif shift or right+shift > advance:
        pen = SVGPathPen(None, ntos=lambda n: f"{n:.2f}".rstrip("0").rstrip(".") or "0")
        parse_path(path, TransformPen(pen, (1, 0, 0, 1, shift, 0)))
        path = pen.getCommands()
        advance = min(limit, max(advance, math.ceil(right+shift+3)))
    if advance > limit:
        raise ValueError("Generated atlas form exceeds bank width")
    return path, advance


def _render_mask(path, advance):
    """Rasterize closed SVG contours for the same descriptive image analyzers."""
    import numpy as np
    from PIL import Image, ImageDraw
    from fontTools.pens.basePen import BasePen
    from fontTools.svgLib.path import parse_path

    class Flatten(BasePen):
        def __init__(self):
            super().__init__(None)
            self.polygons, self.points = [], []

        def _moveTo(self, p):
            if self.points:
                self.polygons.append(self.points)
            self.points = [p]

        def _lineTo(self, p):
            self.points.append(p)

        def _qCurveToOne(self, q, p):
            a = self.points[-1]
            for i in range(1, 4):
                t = i/3
                self.points.append(tuple((1-t)**2*a[k]+2*(1-t)*t*q[k]+t*t*p[k] for k in (0, 1)))

        def _curveToOne(self, b, c, d):
            a = self.points[-1]
            for i in range(1, 5):
                t = i/4
                self.points.append(tuple((1-t)**3*a[k]+3*(1-t)**2*t*b[k]+3*(1-t)*t*t*c[k]
                                         +t**3*d[k] for k in (0, 1)))

        def _closePath(self):
            if self.points:
                self.polygons.append(self.points)
            self.points = []

        def _endPath(self):
            self._closePath()

    pen = Flatten()
    parse_path(path, pen)
    if pen.points:
        pen.polygons.append(pen.points)

    def area(poly):
        return sum(x*v-u*y for (x, y), (u, v) in zip(poly, poly[1:]+poly[:1], strict=True))/2

    polygons = sorted((p for p in pen.polygons if len(p) >= 3), key=lambda p: abs(area(p)), reverse=True)
    if not polygons:
        raise ValueError("Empty atlas outline")
    sign = 1 if area(polygons[0]) > 0 else -1
    image = Image.new("L", (max(32, math.ceil((advance+24)*2)), 200), 255)
    draw = ImageDraw.Draw(image)
    for polygon in polygons:
        draw.polygon([((x+10)*2, (y+5)*2) for x, y in polygon],
                     fill=0 if sign*area(polygon) > 0 else 255)
    gray = np.asarray(image)
    mask = gray < 155
    ys, xs = np.nonzero(mask)
    if not len(xs):
        raise ValueError("Atlas outline is outside its raster canvas")
    box = (int(xs.min()), int(ys.min()), int(xs.max()+1), int(ys.max()+1))
    x0, y0, x1, y1 = box
    return image.crop(box), mask[y0:y1, x0:x1], gray[y0:y1, x0:x1]


def _audit(path, advance):
    from .ink_scan import ink_metrics

    image, mask, gray = _render_mask(path, advance)
    features = _features(mask, gray)
    scan = ink_metrics(image.convert("RGB"))
    features["baseline_residual_px"] = scan["median_baseline_residual_px"]
    features["ink_fraction"] = scan["ink_fraction"]
    return features


def build_atlas(manifest, output, *, variants=100, seed=0):
    """Create separate letter, pair, word and phrase banks in a new directory."""
    manifest, output = Path(manifest).resolve(), Path(output).resolve()
    if output.exists() or not output.parent.is_dir():
        raise ValueError("Atlas output must be a new directory under an existing parent")
    if isinstance(variants, bool) or not isinstance(variants, int) or not 1 <= variants <= 100:
        raise ValueError("variants must be in 1..100")
    records, groups = _read_sources(manifest)
    rng = random.Random(seed)
    counts, summaries = {}, {}
    with TemporaryDirectory(dir=output.parent) as temp:
        folder = Path(temp)/"atlas"
        folder.mkdir()
        for kind in KINDS:
            counts[kind], summaries[kind] = 0, {}
            if not groups[kind]:
                continue
            expanded = 0
            with gzip.GzipFile(filename="", fileobj=(folder/(kind+".svgz")).open("xb"),
                               mode="wb", mtime=0) as stream:
                def write(text):
                    nonlocal expanded
                    content = text.encode("utf-8")
                    expanded += len(content)
                    if expanded > MAX_SVGZ_EXPANDED_BYTES:
                        raise ValueError("Atlas bank exceeds 64 MiB expanded; reduce variants")
                    stream.write(content)

                write('<svg xmlns="http://www.w3.org/2000/svg" data-origin="imagegen-derived"><defs>')
                for key, sources in sorted(groups[kind].items()):
                    hashes = set()
                    errors, widths, residuals = [], [], []
                    for i in range(variants):
                        # Cycle through all source forms before reusing one.
                        base = sources[(i+seed) % len(sources)]
                        target = round(-24+48*((i+rng.random())/variants), 2)
                        mode = base[0]["mode"]
                        care_range = (.78, .95) if mode == "focused" else (.25, .55) if mode == "rushed" else (.25, .95)
                        care = round(rng.uniform(*care_range), 3)
                        weight = round(rng.uniform(.45, 1.8), 3)
                        state = rng.getstate()
                        path, advance = _variant(base, target, care, weight, rng)
                        audit = _audit(path, advance)
                        error = abs(target-audit["slant_proxy_deg"])
                        if error > 12:
                            # One bounded correction, using the same random deformation.
                            corrected = max(-32, min(32, target+.65*(target-audit["slant_proxy_deg"])))
                            rng.setstate(state)
                            other, other_advance = _variant(base, corrected, care, weight, rng)
                            other_audit = _audit(other, other_advance)
                            other_error = abs(target-other_audit["slant_proxy_deg"])
                            if other_error < error:
                                path, advance, audit, error = other, other_advance, other_audit, other_error
                        hashes.add(hashlib.sha256(path.encode()).hexdigest())
                        rec = base[0]
                        errors.append(error)
                        widths.append(audit["stroke_width_proxy_px"])
                        residuals.append(audit["baseline_residual_px"])
                        phrase = ' data-phrase="true"' if kind == "phrases" else ""
                        write(f'<symbol data-text="{html.escape(key, quote=True)}"{phrase} data-advance="{advance}" '
                              f'data-baseline="75" data-source="{rec["id"]}" data-mode="{rec["mode"]}" '
                              f'data-slant="{target}" data-care="{care}" data-weight="{weight}" '
                              f'data-measured-slant="{audit["slant_proxy_deg"]}" '
                              f'data-stroke-width="{audit["stroke_width_proxy_px"]}">'
                              f'<path d="{path}"/></symbol>')
                        counts[kind] += 1
                    summaries[kind][key] = {"source_forms": len(sources), "variants": variants,
                                            "distinct_paths": len(hashes),
                                            "median_slant_error_deg": round(median(errors), 2),
                                            "median_stroke_width_proxy_px": round(median(widths), 2),
                                            "median_baseline_residual_px": round(median(residuals), 2)}
                write("</defs></svg>")
        report = {"origin": "imagegen-derived", "seed": seed, "variants_per_key": variants,
                  "counts": counts, "keys": summaries, "sources": records,
                  "limitations": ["Labels and modes are proposed by the sheet manifest and need review.",
                                  "Variants are geometric augmentations of image-generated forms.",
                                  "Slant and stroke width are image proxies, not physical measurements.",
                                  "Care and mode are simulated controls, not inferred emotions."]}
        (folder/"report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        folder.rename(output)
    return {"output": str(output), "counts": counts, "source_forms": len(records)}


def select_atlas(paths, *, mode="all", slant=0, care=.65, weight=1.1, stroke_width=None,
                 seed=0, profiles=None, dynamic=False):
    """Load a bounded, slant-ranked subset per key from generated atlas banks."""
    if mode not in ("all", "cursive", "print", "slant", "neutral", "focused", "rushed"):
        raise ValueError("Invalid atlas mode")
    if isinstance(slant, bool) or not isinstance(slant, (int, float)) or not math.isfinite(slant) or not -25 <= slant <= 25:
        raise ValueError("Atlas slant must be between -25 and 25 degrees")
    if isinstance(care, bool) or not isinstance(care, (int, float)) or not 0 <= care <= 1:
        raise ValueError("Atlas care must be between 0 and 1")
    if isinstance(weight, bool) or not isinstance(weight, (int, float)) or not .45 <= weight <= 1.8:
        raise ValueError("Atlas weight must be between .45 and 1.8")
    if stroke_width is not None and (isinstance(stroke_width, bool)
            or not isinstance(stroke_width, (int, float)) or not 1 <= stroke_width <= 50):
        raise ValueError("Atlas stroke width proxy must be between 1 and 50 pixels")
    rng = random.Random(seed)
    result = {}
    for path in map(Path, paths):
        forms = load_glyphs(path)
        if path.suffix.lower() == ".svgz":
            with gzip.open(path, "rb") as stream:
                raw = stream.read(MAX_SVGZ_EXPANDED_BYTES+1)
        else:
            raw = path.read_bytes()
        root = ET.fromstring(raw)
        if root.get("data-origin") != "imagegen-derived":
            raise ValueError("Expected imagegen-derived atlas")
        candidates, index = {}, {}
        for symbol in root.iter("{http://www.w3.org/2000/svg}symbol"):
            key = symbol.get("data-text")
            n = index.get(key, 0)
            index[key] = n+1
            angle = float(symbol.get("data-measured-slant", symbol.get("data-slant")))
            kind = symbol.get("data-mode")
            # Mode is a source-sheet label. Prefer matching sheets when available.
            form_care = float(symbol.get("data-care"))
            form_weight = float(symbol.get("data-weight"))
            score = (abs(angle-slant) + 12*abs(form_care-care) + 3*abs(form_weight-weight)
                     + (18 if mode != "all" and kind != mode else 0))
            if stroke_width is not None:
                score += 1.5*abs(float(symbol.get("data-stroke-width"))-stroke_width)
            profile = dict(slant=angle, care=form_care, weight=form_weight, mode=kind,
                           source=symbol.get("data-source", "").split("-")[0],
                           stroke_width=float(symbol.get("data-stroke-width")))
            candidates.setdefault(key, []).append((score+rng.uniform(0, 6), forms[key][n], profile))
        for key, options in candidates.items():
            options.sort(key=lambda item: item[0])
            chosen = options[:12]
            if dynamic and len(options) > 12:
                # Preserve focused and rushed examples for changes along the mood timeline.
                chosen = options[:8]
                for wanted in ("focused", "rushed"):
                    candidate = next((item for item in options if item[2]["mode"] == wanted
                                      and item not in chosen), None)
                    if candidate:
                        chosen.append(candidate)
                chosen += [item for item in options if item not in chosen][:12-len(chosen)]
            result[key] = [form for _, form, _ in chosen]
            if profiles is not None:
                profiles[key] = [profile for _, _, profile in chosen]
    return result, set(result)


def preview_atlas(bank, output, keys, *, columns=5):
    """Export measured slant quantiles as a labeled, local visual review sheet."""
    from PIL import Image, ImageDraw, ImageFont, ImageOps

    bank, output = Path(bank), Path(output)
    if not 1 <= len(keys) <= 16 or not 2 <= columns <= 8:
        raise ValueError("Preview requires 1..16 keys and 2..8 columns")
    if output.suffix.lower() != ".png" or output.exists() or not output.parent.is_dir():
        raise ValueError("Preview output must be a new PNG in an existing directory")
    forms = load_glyphs(bank)
    if bank.suffix.lower() == ".svgz":
        with gzip.open(bank, "rb") as stream:
            raw = stream.read(MAX_SVGZ_EXPANDED_BYTES+1)
    else:
        raw = bank.read_bytes()
    root = ET.fromstring(raw)
    if root.get("data-origin") != "imagegen-derived":
        raise ValueError("Expected imagegen-derived atlas")
    metadata = {}
    for symbol in root.iter("{http://www.w3.org/2000/svg}symbol"):
        key = symbol.get("data-text")
        metadata.setdefault(key, []).append((float(symbol.get("data-measured-slant")),
                                              symbol.get("data-mode")))
    if any(key not in forms or key not in metadata for key in keys):
        raise ValueError("Preview keys must exist in the selected bank")
    try:
        from matplotlib.font_manager import FontProperties, findfont
        font = ImageFont.truetype(findfont(FontProperties(family="DejaVu Sans")), 15)
    except ImportError as exc:
        raise ValueError("Preview requires the handwriting extra") from exc
    cell_w, cell_h, label_w, margin = 240, 126, 160, 16
    canvas = Image.new("RGB", (margin*2+label_w+cell_w*columns, margin*2+cell_h*len(keys)), "white")
    draw = ImageDraw.Draw(canvas)
    for row, key in enumerate(keys):
        y = margin+row*cell_h
        draw.text((margin, y+35), key, fill="#26334a", font=font)
        ranked = sorted(range(len(forms[key])), key=lambda i: metadata[key][i][0])
        for col in range(columns):
            i = ranked[round(col*(len(ranked)-1)/(columns-1))]
            paths, advance, _ = forms[key][i]
            image, _, _ = _render_mask(" ".join(paths), advance)
            image = ImageOps.colorize(image, "#182858", "white")
            image.thumbnail((cell_w-18, cell_h-38), Image.Resampling.LANCZOS)
            x = margin+label_w+col*cell_w
            canvas.paste(image, (x+(cell_w-image.width)//2, y+5))
            angle, mode = metadata[key][i]
            draw.text((x+10, y+cell_h-27), f"{angle:+.0f}°  {mode}", fill="#42536d", font=font)
        draw.line((margin, y+cell_h-1, canvas.width-margin, y+cell_h-1), fill="#dce1ea")
    with output.open("xb") as stream:
        canvas.save(stream, format="PNG")
    return str(output.resolve())


def preview_sources(manifest, output):
    """Create labeled crop sheets for checking proposed image-generation labels."""
    from PIL import Image, ImageDraw, ImageFont
    from matplotlib.font_manager import FontProperties, findfont

    manifest, output = Path(manifest).resolve(), Path(output).resolve()
    if output.exists() or not output.parent.is_dir():
        raise ValueError("Source review output must be a new directory")
    records, _ = _read_sources(manifest)
    sheets = json.loads(manifest.read_text(encoding="utf-8-sig"))["sheets"]
    font = ImageFont.truetype(findfont(FontProperties(family="DejaVu Sans")), 14)
    with TemporaryDirectory(dir=output.parent) as temp:
        folder = Path(temp)/"review"
        folder.mkdir()
        for i, sheet in enumerate(sheets, 1):
            entries = [r for r in records if r["id"].startswith(f"{i:02d}-")]
            if not entries:
                continue
            cols = len(sheet["rows"][0])
            rows = len(sheet["rows"])
            cell_w, cell_h = (260 if sheet["kind"] == "phrases" else 175), 110
            canvas = Image.new("RGB", (cols*cell_w, rows*cell_h), "white")
            draw = ImageDraw.Draw(canvas)
            with Image.open(manifest.parent/sheet["image"]) as source:
                for record in entries:
                    _, row, col = map(int, record["id"].split("-"))
                    x, y = (col-1)*cell_w, (row-1)*cell_h
                    crop = source.crop(record["box"]).convert("RGB")
                    crop.thumbnail((cell_w-12, cell_h-30), Image.Resampling.LANCZOS)
                    canvas.paste(crop, (x+(cell_w-crop.width)//2, y+3))
                    draw.text((x+5, y+cell_h-22), record["key"], fill="#26334a", font=font)
            canvas.save(folder/f"sheet-{i:02d}.png")
        folder.rename(output)
    return str(output)
