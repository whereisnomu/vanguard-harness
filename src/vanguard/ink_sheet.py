"""Printable handwriting worksheet and normalized scan regions."""
import io
import json
import subprocess
from pathlib import Path

from .documents import _default_font

SAMPLES = list("АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯабвгдеёжзийклмнопрстуфхцчшщъыьэюя"
               "0123456789+-=()[]/:;,.!?xyzXYZabcntkπΔ") + "ст пр ен ни ие ого по но на ре ал".split()


def worksheet(stem):
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen.canvas import Canvas

    font = _default_font()
    if not font:
        raise ValueError("Worksheet needs a local Unicode font")
    pdfmetrics.registerFont(TTFont("Sheet", str(font)))
    data = io.BytesIO()
    page = Canvas(data, pagesize=(595, 842))
    entries = []
    for i, key in enumerate(SAMPLES):
        slot = i % 60
        if slot == 0:
            if i:
                page.showPage()
            page.setFont("Sheet", 19)
            page.drawString(30, 797, "Образцы почерка")
            page.setFont("Sheet", 11)
            page.drawRightString(565, 798, f"Лист {1 + i // 60}")
            page.drawString(30, 773, "Пиши в светлых рамках по одному образцу. Оставь небольшой отступ от краёв.")
            page.drawString(30, 754, "Сканируй весь лист прямо, без обрезки полей. Сохрани порядок страниц.")
        x, y = 30 + 89 * (slot % 6), 115 + 67 * (slot // 6)
        page.setFont("Sheet", 13)
        page.drawString(x, 842 - y - 13, key)
        page.setStrokeColorRGB(.72, .79, .85)
        page.rect(x, 842 - y - 59, 81, 41)
        entries.append(dict(text=key, page=1 + i // 60,
                            box=[x + 2, y + 20, x + 79, y + 57],
                            height={".": 10, ",": 16, "-": 10, "=": 24}.get(
                                key, 63 if key.isupper() or key.isdigit() else 48),
                            descent=12 if key in "друфцщзy" else 0))
    page.save()
    path = Path(str(stem) + ".pdf")
    manifest = Path(str(stem) + ".json")
    if path.exists() or manifest.exists():
        raise FileExistsError("Choose a new worksheet stem")
    with path.open("xb") as f:
        f.write(data.getvalue())
    with manifest.open("x", encoding="utf-8") as f:
        json.dump(dict(canvas=[595, 842], glyphs=entries), f, ensure_ascii=False, indent=2)
    return dict(sheet=str(path), manifest=str(manifest), samples=len(entries))


def scan_regions(scan, manifest, entries, directory):
    from PIL import Image, ImageOps

    width, height = manifest["canvas"]
    if not all(type(v) is int and 0 < v <= 100000 for v in (width, height)):
        raise ValueError("invalid canvas")
    scan = Path(scan).resolve(strict=True)
    pages = {}
    for i, entry in enumerate(entries):
        page = entry.get("page", 1)
        if type(page) is not int or not 1 <= page <= 500:
            raise ValueError("invalid page")
        pages.setdefault(page, []).append((i, entry))
    for page, regions in pages.items():
        if scan.suffix.lower() == ".pdf":
            base = directory / "page"
            subprocess.run(["pdftoppm", "-scale-to", "3000", "-f", str(page), "-l", str(page),
                            "-singlefile", "-png", str(scan), str(base)], check=True, timeout=60)
            source = base.with_suffix(".png")
        else:
            if page != 1:
                raise ValueError("Use a PDF for multiple pages")
            source = scan
        with Image.open(source) as raw:
            if raw.width * raw.height > 40000000:
                raise ValueError("scan exceeds 40 megapixels")
            image = ImageOps.exif_transpose(raw).convert("L")
        sx, sy = image.width / width, image.height / height
        if abs(sx / sy - 1) > .04:
            raise ValueError("scan proportions differ from manifest canvas")
        for i, entry in regions:
            x, y, r, b = entry["box"]
            if not (0 <= x < r <= width and 0 <= y < b <= height):
                raise ValueError(f"invalid region {i + 1}")
            crop = image.crop((round(x*sx), round(y*sy), round(r*sx), round(b*sy)))
            entry["image"] = f"sample-{i}.png"
            crop.save(directory / entry["image"])
