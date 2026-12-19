"""Simple local SVG and PDF preview rendering for reviewed banks."""
import html
import io
import random

PAGE_W, PAGE_H = 595.28, 841.89

def _svg(page):
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="210mm" height="297mm" '
           f'viewBox="0 0 {PAGE_W} {PAGE_H}">', '<rect width="100%" height="100%" fill="white"/>']
    for d, matrix, *color in page:
        transform = " ".join(f"{n:.5f}" for n in matrix)
        ink = color[0] if color else "#162858"
        out.append(f'<path d="{html.escape(d, quote=True)}" transform="matrix({transform})" fill="{ink}"/>')
    return ("\n".join(out) + "\n</svg>\n").encode("utf-8")


def _pdf(pages):
    try:
        from fontTools.pens.recordingPen import RecordingPen
        from fontTools.svgLib.path import parse_path
        from reportlab.pdfgen import canvas
    except ImportError as exc:
        raise ValueError("install the handwriting extra to render PDF") from exc
    data = io.BytesIO()
    pdf = canvas.Canvas(data, pagesize=(PAGE_W, PAGE_H), pageCompression=1)
    cache = {}
    for page in pages:
        pdf.saveState()
        pdf.transform(1, 0, 0, -1, 0, PAGE_H)
        pdf.setFillColorRGB(22 / 255, 40 / 255, 88 / 255)
        for d, matrix, *color in page:
            if d not in cache:
                pen = RecordingPen()
                parse_path(d, pen)
                cache[d] = pen.value
            pdf.saveState()
            if color:
                pdf.setFillColor(color[0])
            pdf.transform(*matrix)
            path = pdf.beginPath()
            current = (0, 0)
            for op, args in cache[d]:
                if op == "moveTo":
                    path.moveTo(*args[0])
                    current = args[0]
                elif op == "lineTo":
                    path.lineTo(*args[0])
                    current = args[0]
                elif op == "curveTo":
                    path.curveTo(*args[0], *args[1], *args[2])
                    current = args[2]
                elif op == "qCurveTo":
                    control, end = args
                    p1 = tuple(current[i] + 2 / 3 * (control[i] - current[i]) for i in (0, 1))
                    p2 = tuple(end[i] + 2 / 3 * (control[i] - end[i]) for i in (0, 1))
                    path.curveTo(*p1, *p2, *end)
                    current = end
                elif op in ("closePath", "endPath"):
                    if op == "closePath":
                        path.close()
                else:
                    raise ValueError(f"unsupported SVG path operation: {op}")
            pdf.drawPath(path, stroke=0, fill=1, fillMode=1)
            pdf.restoreState()
        pdf.restoreState()
        pdf.showPage()
    pdf.save()
    return data.getvalue()


def _segments(word, keys):
    result = []
    position = 0
    while position < len(word):
        match = next((key for key in keys if word.startswith(key, position)), None)
        if match is None:
            result.append(word[position])
            position += 1
        else:
            result.append(match)
            position += len(match)
    return result


def coverage(doc, bank):
    keys = sorted(bank, key=len, reverse=True)
    words = [doc["title"], *(block["text"] for block in doc["blocks"])]
    missing = {part for text in words for word in text.split()
               for part in _segments(word, keys) if part not in bank}
    return dict(samples=sum(map(len, bank.values())), distinct=len(bank),
                missing_text=sorted(missing), missing_math=[], typeset_formulas=0)


def layout(doc, bank, seed=0):
    """Lay out preview text using the observed glyph outlines."""
    if coverage(doc, bank)["missing_text"]:
        raise ValueError("Preview contains missing glyphs")
    keys = sorted(bank, key=len, reverse=True)
    rng = random.Random(seed)
    pages, page = [], []
    x, y = 56, 84
    scale = 0.72
    for text in [doc["title"], *(block["text"] for block in doc["blocks"])]:
        for word in text.split():
            parts = _segments(word, keys)
            forms = [rng.choice(bank[part]) for part in parts]
            width = sum(form[1] * scale for form in forms)
            if x + width > PAGE_W - 56 and x > 56:
                x, y = 56, y + 32
            if y > PAGE_H - 56:
                pages.append(page)
                page, x, y = [], 56, 84
            for paths, advance, baseline in forms:
                for path in paths:
                    page.append((path, (scale, 0, 0, scale, x, y - baseline * scale)))
                x += advance * scale
            x += 10
        x, y = 56, y + 36
    if page:
        pages.append(page)
    return pages
