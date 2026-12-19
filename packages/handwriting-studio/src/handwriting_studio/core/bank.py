"""Local onboarding artifacts, explicit review and renderer-compatible banks."""

import base64
from hashlib import sha256
from io import BytesIO
import json
import re
import xml.etree.ElementTree as ET

from .features import summarize_features
from .layout import validate_layout
from .review import apply_review
from .scan import MAX_BYTES, SCALE, crop_candidate, local_path, read_scan, rectify
from .vectors import reviewed_bank

_ID = re.compile(r"p[0-9]{3}-c[0-9]{2}")


def new_output(path):
    """Create a fresh local directory outside Git checkouts. Never overwrite."""
    path = local_path(path)
    if ".." in path.parts or path.exists() or path.is_symlink() or not path.parent.is_dir():
        raise ValueError("Output must be a new directory with an existing parent")
    if any(p.is_symlink() or p.is_junction() for p in (path.parent, *path.parent.parents)):
        raise ValueError("Output parent must not contain symlinks")
    if any((p / ".git").exists() for p in (path.parent, *path.parent.parents)):
        raise ValueError("Keep handwriting output outside Git checkouts")
    path.mkdir()
    return path


def write_json(path, data):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write("\n")


def read_json(path, limit=2 * 1024 * 1024):
    path = local_path(path)
    if not path.is_file() or path.stat().st_size > limit:
        raise ValueError("Expected a bounded local JSON file")

    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Duplicate JSON key")
            result[key] = value
        return result

    try:
        return json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)
    except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ValueError("Invalid JSON") from exc


def _png(image):
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _write(path, data):
    with path.open("xb") as stream:
        stream.write(data)


def extract_pages(layout, pages, output, *, corners=None):
    """Extract explicitly selected page numbers. No source path is recorded."""
    layout = validate_layout(layout)
    if not isinstance(pages, dict) or not pages or len(pages) > len(layout["pages"]):
        raise ValueError("Select one or more worksheet pages")
    if any(type(n) is not int or not 1 <= n <= len(layout["pages"]) for n in pages):
        raise ValueError("Invalid worksheet page number")
    corners = corners or {}
    if not isinstance(corners, dict) or corners.keys() - pages.keys():
        raise ValueError("Corners must refer to selected pages")
    records, images, sources = [], {}, []
    for number, path in sorted(pages.items()):
        source, digest = read_scan(path)
        image, marks = rectify(source, corners.get(number))
        sources.append(
            {
                "page": number,
                "sha256": digest,
                "size_px": list(source.size),
                "marks_px": [list(p) for p in marks],
            }
        )
        for cell in layout["pages"][number - 1]["cells"]:
            candidate = crop_candidate(image, cell, number)
            crop = _png(candidate.pop("image"))
            candidate.pop("mask")
            candidate["crop_sha256"] = sha256(crop).hexdigest()
            records.append(candidate)
            images[candidate["id"]] = crop
    manifest = {"version": 1, "layout": layout, "threshold": 150, "sources": sources, "candidates": records}
    target = new_output(output)
    (target / "crops").mkdir()
    for key, data in images.items():
        _write(target / "crops" / f"{key}.png", data)
    write_json(target / "manifest.json", manifest)
    write_json(target / "decisions.json", {})
    _write(target / "review.html", review_html(records, images).encode("utf-8"))
    return {
        "candidates": len(records),
        "flagged": sum(bool(c["flags"]) for c in records),
        "missing_pages": sorted(set(range(1, len(layout["pages"]) + 1)) - pages.keys()),
    }


def review_html(records, images):
    rows = []
    for item in records:
        rows.append(
            {
                "id": item["id"],
                "text": item["text"],
                "flags": item["flags"],
                "image": base64.b64encode(images[item["id"]]).decode("ascii"),
            }
        )
    data = (
        json.dumps(rows, ensure_ascii=True)
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )
    return """<!doctype html><html lang="ru"><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
<title>Проверка образцов</title><style>
body{font:16px system-ui;margin:1.5rem;color:#172536}#grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(170px,1fr));gap:10px}
article{border:1px solid #bbb;padding:8px}article img{width:100%;height:auto;background:white}input{width:90%}button,select{margin:4px;padding:5px}.flag{color:#984000}
</style><h1>Проверка образцов</h1><p>Проверь подписи и штрихи. Отмеченные образцы требуют внимания. В банк попадут только принятые.</p>
<button id="clean">Принять чистые</button><button id="save">Скачать decisions.json</button><span id="status"></span><div id="grid"></div>
<script>const rows=DATA, decisions={}, controls={};
function update(){document.getElementById('status').textContent='Решений: '+Object.keys(decisions).length+' / '+rows.length;}
for(const row of rows){const a=document.createElement('article'), img=document.createElement('img'), title=document.createElement('strong'), label=document.createElement('input'), select=document.createElement('select'), flag=document.createElement('p');
img.src='data:image/png;base64,'+row.image;title.textContent=row.id+' · '+row.text;label.value=row.flags.includes("unlabeled")?"":row.text;flag.textContent=row.flags.join(', ');flag.className='flag';
for(const [v,t] of [['','Ожидает'],['accept','Принять'],['reject','Отклонить']]){const o=document.createElement('option');o.value=v;o.textContent=t;select.append(o);}
function change(){if(!select.value)delete decisions[row.id];else if(select.value==='reject')decisions[row.id]={action:'reject'};else decisions[row.id]={action:'accept',text:label.value};update();}
select.onchange=label.oninput=change;controls[row.id]={select,change};a.append(title,img,label,select,flag);document.getElementById('grid').append(a);}
document.getElementById('clean').onclick=()=>{for(const r of rows)if(!r.flags.length&&!controls[r.id].select.value){controls[r.id].select.value='accept';controls[r.id].change();}};
document.getElementById('save').onclick=()=>{const blob=new Blob([JSON.stringify(decisions,null,2)],{type:'application/json'}),a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download='decisions.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);};update();</script></html>""".replace(
        "DATA", data
    )


def load_candidates(folder):
    folder = local_path(folder)
    if any(p.is_symlink() or p.is_junction() for p in (folder, *folder.parents)):
        raise ValueError("Candidate directory must not contain links")
    manifest_path = folder / "manifest.json"
    if manifest_path.is_symlink() or manifest_path.is_junction():
        raise ValueError("Invalid manifest path")
    manifest = read_json(manifest_path)
    if not isinstance(manifest, dict) or manifest.get("version") != 1 or manifest.get("threshold") != 150:
        raise ValueError("Unsupported candidate manifest")
    raw_layout = manifest.get("layout")
    if isinstance(raw_layout, dict) and raw_layout.get("set") == "freeform":
        from .freeform import validate_freeform

        layout = validate_freeform(raw_layout)
    else:
        layout = validate_layout(raw_layout)
    expected = {c["id"]: (p["number"], c) for p in layout["pages"] for c in p["cells"]}
    records = manifest.get("candidates")
    if not isinstance(records, list) or not 1 <= len(records) <= len(expected):
        raise ValueError("Invalid candidate count")
    result, seen = [], set()
    from PIL import Image
    from .features import measure_mask

    for item in records:
        if not isinstance(item, dict):
            raise ValueError("Invalid candidate")
        key = item.get("id")
        if not isinstance(key, str) or not _ID.fullmatch(key) or key not in expected or key in seen:
            raise ValueError("Invalid or duplicate candidate ID")
        seen.add(key)
        page, cell = expected[key]
        if item.get("text") != cell["text"] or item.get("page") != page or item.get("box") != cell["box"]:
            raise ValueError("Candidate differs from the worksheet map")
        path = folder / "crops" / f"{key}.png"
        if (
            path.is_symlink()
            or path.is_junction()
            or (folder / "crops").is_symlink()
            or (folder / "crops").is_junction()
            or not path.is_file()
            or path.stat().st_size > MAX_BYTES
        ):
            raise ValueError("Invalid crop path or size")
        raw = path.read_bytes()
        if sha256(raw).hexdigest() != item.get("crop_sha256"):
            raise ValueError("Crop fingerprint mismatch")
        x, y, r, b = cell["box"]
        freeform = layout["set"] == "freeform"
        expected_size = tuple(cell["crop_size"]) if freeform else ((r - x) * SCALE, (b - y) * SCALE)
        with Image.open(BytesIO(raw)) as image:
            if image.format != "PNG" or image.size != expected_size:
                raise ValueError("Invalid crop dimensions")
            values = image.convert("L").point(lambda v: 1 if v < 150 else 0).tobytes()
        width = expected_size[0]
        mask = [values[i : i + width] for i in range(0, len(values), width)]
        baseline, unit = (
            (cell["baseline"], cell["x_height"])
            if freeform
            else ((cell["baseline"] - y) * SCALE, cell["x_height"] * SCALE)
        )
        features = measure_mask(mask, baseline=baseline, x_height=unit)
        flags = features["flags"] + (
            [
                "estimated_geometry",
                "transcript_alignment" if layout["alignment"] == "transcript" else "unlabeled",
            ]
            if freeform
            else []
        )
        result.append(
            {
                "id": key,
                "text": cell["text"],
                "page": page,
                "box": cell["box"],
                "baseline": baseline,
                "x_height": unit,
                "mask": mask,
                "features": features,
                "flags": flags,
                "crop_sha256": item["crop_sha256"],
            }
        )
    return layout, result


def bank_svg(bank):
    root = ET.Element(
        "svg",
        {
            "xmlns": "http://www.w3.org/2000/svg",
            "viewBox": "0 0 100 100",
            "data-origin": "worksheet-observed",
        },
    )
    defs = ET.SubElement(root, "defs")
    for key, forms in sorted(bank.items()):
        for paths, advance, baseline in forms:
            symbol = ET.SubElement(
                defs,
                "symbol",
                {
                    "data-text": key,
                    "viewBox": "0 0 100 100",
                    "data-advance": str(advance),
                    "data-baseline": str(baseline),
                },
            )
            for path in paths:
                ET.SubElement(symbol, "path", {"d": path})
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def export_bank(folder, decisions, output, *, text=None, seed=19, renderer=None):
    layout_map, candidates = load_candidates(folder)
    review = apply_review(candidates, decisions)
    accepted = review["accepted"]
    if not accepted:
        raise ValueError("No accepted samples. Review candidates first")
    bank = reviewed_bank(accepted)
    if renderer is None:
        from . import preview as renderer
    _pdf, _svg, coverage, layout = renderer._pdf, renderer._svg, renderer.coverage, renderer.layout

    if text is None:
        labels = list(bank)[:20]
        doc = {"title": labels[0], "blocks": [{"text": " ".join(labels[1:])}] if len(labels) > 1 else []}
    else:
        if not isinstance(text, str) or not text.strip() or len(text) > 300:
            raise ValueError("Preview text must contain 1..300 characters")
        doc = {"title": text, "blocks": []}
    cov = coverage(doc, bank)
    pages = [] if cov["missing_text"] else layout(doc, bank, seed=seed)
    previews = [_svg(page) for page in pages]
    pdf = _pdf(pages) if pages else None
    expected = {c["text"] for p in layout_map["pages"] for c in p["cells"]}
    report = {
        "version": 1,
        "layout_sha256": layout_map["sha256"],
        "seed": seed,
        "accepted_count": len(accepted),
        "rejected": review["rejected"],
        "pending": review["pending"],
        "missing_labels": sorted(expected - bank.keys()),
        "features": summarize_features([(s["text"], s["features"]) for s in accepted]),
        "provenance": [
            {k: s[k] for k in ("id", "text", "original_text", "page", "box", "crop_sha256", "flags")}
            for s in accepted
        ],
        "preview_coverage": cov,
        "preview_pages": len(previews),
        "limitations": [
            "Geometry is measured from visible ink. Pressure and stroke order are unknown.",
            "Labels and likeness require human review.",
        ],
    }
    svg = bank_svg(bank)
    target = new_output(output)
    _write(target / "bank.svg", svg)
    write_json(target / "profile.json", report)
    if pdf is not None:
        _write(target / "preview.pdf", pdf)
    for i, page in enumerate(previews, 1):
        _write(target / f"preview-{i:03d}.svg", page)
    return {
        "accepted": len(accepted),
        "missing_labels": len(report["missing_labels"]),
        "preview_pages": len(previews),
        "missing_preview_text": cov["missing_text"],
    }


def extract_freeform(path, lines, output):
    """Segment one explicitly selected scan using its supplied transcript."""
    from PIL import Image
    from .freeform import freeform_layout, segment_freeform, segment_unlabeled, validate_freeform

    source, digest = read_scan(path)
    sized = source.copy()
    sized.thumbnail((1800, 2400), Image.Resampling.LANCZOS)
    candidates = segment_unlabeled(source) if lines is None else segment_freeform(source, lines)
    layout = validate_freeform(
        freeform_layout(candidates, sized.size, alignment="manual" if lines is None else "transcript")
    )
    records, images = [], {}
    for item in candidates:
        item = item.copy()
        crop = _png(item.pop("image"))
        item["crop_sha256"] = sha256(crop).hexdigest()
        records.append(item)
        images[item["id"]] = crop
    manifest = {
        "version": 1,
        "layout": layout,
        "threshold": 150,
        "sources": [{"page": 1, "sha256": digest, "size_px": list(source.size)}],
        "candidates": records,
    }
    target = new_output(output)
    (target / "crops").mkdir()
    for key, data in images.items():
        _write(target / "crops" / f"{key}.png", data)
    write_json(target / "manifest.json", manifest)
    write_json(target / "decisions.json", {})
    _write(target / "review.html", review_html(records, images).encode("utf-8"))
    return {"candidates": len(records), "flagged": len(records), "missing_pages": []}
