"""Render a comparison sheet for the handwriting care scale."""

import io
from pathlib import Path


def generate_care_scale(text, glyphs, style_path, output, *, extra=(), pairs=(), seed=0, size=24, dpi=144,
                        shape_scale=False, stroke_bank=None):
    """Write PNG and PDF previews using the same sample and seed at five care levels."""
    from PIL import Image, ImageChops, ImageDraw, ImageFont
    from matplotlib.font_manager import FontProperties, findfont

    from .handwriting import coverage, layout, load_ink_bank
    from .ink_pace import MoodMap
    from .ink_pairs import add_pairs
    from .ink_png import render_page
    from .ink_style import read_style

    if not isinstance(text, str) or not text.strip() or len(text) > 70 or "\n" in text or "\r" in text:
        raise ValueError("care scale text must contain 1..70 characters on one line")
    if not 72 <= dpi <= 300 or not isinstance(dpi, int):
        raise ValueError("PNG dpi must be an integer between 72 and 300")
    stem = Path(output).expanduser().resolve()
    targets = [Path(str(stem) + suffix) for suffix in (".png", ".pdf")]
    if not stem.parent.is_dir():
        raise ValueError("output directory must already exist")
    for target in targets:
        if target.exists():
            raise FileExistsError(f"output already exists: {target}")

    bank = load_ink_bank(glyphs, style_path, extra)
    synthetic_pairs = add_pairs(bank, pairs)
    style = read_style(style_path)
    style.update(synthetic_pairs=synthetic_pairs, forward_contacts=True, bridge_guard=True)
    doc = {"title": text, "blocks": []}
    missing = coverage(doc, bank)["missing_text"]
    if missing:
        raise ValueError(f"Missing text samples: {missing}")

    samples, measurements = [], []
    first_mask = None
    levels = ["observed", "cursive", "print", "mixed"] if stroke_bank else [0, 25, 50, 75, 100]
    for level in levels:
        render_bank = bank
        render_style = style
        if stroke_bank:
            from .ink_strokes_bank import apply_stroke_bank

            render_bank = {key: list(forms) for key, forms in bank.items()}
            if level == "mixed":
                render_style = dict(style, stroke_starts={key: len(forms) for key, forms in bank.items()})
            if level != "observed":
                apply_stroke_bank(render_bank, stroke_bank, level)
            if level in ("print", "cursive"):
                render_style = dict(style, join_probability=.05 if level == "print" else .9)
        shape_options = ({"roundness": .75} if stroke_bank else
                         {"roundness": level/100} if shape_scale else {})
        pages = layout(doc, render_bank, seed=seed, size=size, style=render_style, natural_ink=True,
                       mood_map=MoodMap.constant_care(50 if shape_scale or stroke_bank else level), **shape_options)
        if len(pages) != 1:
            raise ValueError("care scale sample exceeds one page")
        with Image.open(io.BytesIO(render_page(pages[0], dpi))) as rendered:
            image = rendered.convert("RGB")
        bounds = ImageChops.difference(image, Image.new("RGB", image.size, "white")).getbbox()
        if not bounds:
            raise ValueError("care scale sample contains no visible ink")
        measurements.append({"level": level, "ink_width_px": bounds[2]-bounds[0],
                             "ink_height_px": bounds[3]-bounds[1]})
        if shape_scale:
            mask = ImageChops.difference(image, Image.new("RGB", image.size, "white")).convert("L")
            mask = mask.point(lambda p: 255 if p > 32 else 0)
            if first_mask is None:
                first_mask = mask
            intersection = ImageChops.darker(first_mask, mask).histogram()[255]
            union = ImageChops.lighter(first_mask, mask).histogram()[255]
            measurements[-1]["ink_iou_vs_level_0"] = round(intersection/max(1, union), 4)
        samples.append((level, image.crop((0, 0, min(image.width, bounds[2]+12),
                                           min(image.height, bounds[3]+12)))))

    scale = dpi / 144
    margin, label_width, gap = (round(n*scale) for n in (28, 155, 18))
    font = ImageFont.truetype(findfont(FontProperties(family="DejaVu Sans")), max(12, round(21*scale)))
    width = max(image.width for _, image in samples) + label_width + 2*margin
    height = sum(image.height for _, image in samples) + gap*len(samples) + 2*margin
    sheet = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(sheet)
    y = margin
    for level, image in samples:
        label = level if stroke_bank else f"{level} / 100"
        draw.text((margin, y + round(20*scale)), label, font=font, fill="#34445c")
        sheet.paste(image, (margin+label_width, y))
        y += image.height + gap
        if level != levels[-1]:
            draw.line((margin, y-gap//2, width-margin, y-gap//2), fill="#dce1ea", width=1)

    buffers = []
    for fmt in ("PNG", "PDF"):
        buffer = io.BytesIO()
        sheet.save(buffer, format=fmt, resolution=dpi)
        buffers.append(buffer.getvalue())
    created = []
    try:
        for target, content in zip(targets, buffers, strict=True):
            with target.open("xb") as stream:
                created.append(target)
                stream.write(content)
    except Exception:
        for target in created:
            target.unlink(missing_ok=True)
        raise
    return {"files": [str(path) for path in targets], "levels": levels,
            "seed": seed, "scale": "letterform" if stroke_bank else "roundness" if shape_scale else "care",
            "measurements": measurements}
