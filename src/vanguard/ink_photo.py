"""Import manually labeled, local photo regions as a separate observed SVG bank."""

import hashlib
import json
import math
from pathlib import Path

from .glyphs import _trace


def photo_bank(image_path, manifest_path, output, *, ink="blue", rotation=0):
    import tempfile
    from PIL import Image

    source, manifest, target = map(Path, (image_path, manifest_path, output))
    if source.stat().st_size > 50*1024*1024:
        raise ValueError("photo exceeds 50 MiB")
    if target.suffix.lower() != ".svg" or target.exists():
        raise ValueError("output must be a new .svg file")
    if ink not in ("blue", "dark") or rotation not in (0, 90, 180, 270):
        raise ValueError("ink must be blue or dark and rotation a right angle")
    if manifest.stat().st_size > 65536:
        raise ValueError("photo manifest exceeds 64 KiB")
    data = json.loads(manifest.read_text(encoding="utf-8-sig"))
    samples = data.get("samples") if isinstance(data, dict) else None
    if not isinstance(samples, list) or not 1 <= len(samples) <= 200:
        raise ValueError("photo manifest requires 1..200 samples")
    import numpy as np
    import html

    with Image.open(source) as image:
        if image.width*image.height > 25_000_000:
            raise ValueError("photo exceeds 25 megapixels")
        image = image.convert("RGB").rotate(rotation, expand=True)
    symbols = []
    with tempfile.TemporaryDirectory() as temporary:
        for i, sample in enumerate(samples):
            if not isinstance(sample, dict):
                raise ValueError("invalid photo sample")
            text, box = sample.get("text"), sample.get("box")
            height, descent = sample.get("height", 45), sample.get("descent", 0)
            if (not isinstance(text, str) or not 1 <= len(text) <= 16 or any(c.isspace() for c in text)
                    or not isinstance(box, list) or len(box) != 4
                    or any(isinstance(v, bool) or not isinstance(v, int) for v in box)
                    or isinstance(height, bool) or not isinstance(height, (int, float))
                    or isinstance(descent, bool) or not isinstance(descent, (int, float))
                    or not math.isfinite(height) or not math.isfinite(descent)
                    or not 10 <= height <= 70 or not 0 <= descent <= min(height, 25)):
                raise ValueError("invalid text, box, height or descent")
            x0, y0, x1, y1 = box
            if not (0 <= x0 < x1 <= image.width and 0 <= y0 < y1 <= image.height
                    and (x1-x0)*(y1-y0) <= 2_000_000):
                raise ValueError("sample box is outside the rotated photo or too large")
            rgb = np.asarray(image.crop(tuple(box))).astype(np.int16)
            r, g, b = rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2]
            if ink == "blue":
                gray = (r+g+b)/3
                mask = ((b-r >= 5) & (gray < 150)) | (gray < 95)
            else:
                mask = (r+g+b)/3 < 105
            mask_image = Image.fromarray(np.where(mask, 0, 255).astype("uint8"))
            mask_image = mask_image.resize((mask_image.width*2, mask_image.height*2), Image.Resampling.LANCZOS)
            crop = Path(temporary) / f"{i}.png"
            mask_image.save(crop)
            path, advance = _trace(crop, height, descent, 150)
            if len(path) > 100000:
                raise ValueError("photo contour exceeds size limit")
            symbols.append(f'<symbol data-text="{html.escape(text, quote=True)}" '
                           f'data-advance="{advance}" data-baseline="75"><path d="{path}"/></symbol>')
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    body = (f'<svg xmlns="http://www.w3.org/2000/svg" data-origin="local-photo" '
            f'data-source-sha256="{digest}"><defs>\n' + "\n".join(symbols) + "\n</defs></svg>\n")
    with target.open("x", encoding="utf-8") as stream:
        stream.write(body)
    return {"output": str(target.resolve()), "samples": len(symbols), "origin": "local-photo",
            "source_sha256": digest}
