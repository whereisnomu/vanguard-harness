"""Audit rendered handwritten page PNGs for places that need human review.

The audit works on raster page images plus a JSON manifest with line and word
boxes. It does not read personal scans on its own, does not use OCR and does not
call the network. Measurements select review candidates; they are not proof of
legibility or authorship. Pillow is an optional dependency and is imported only
when an audit runs.
"""
from __future__ import annotations

import json
import math
import re
from collections import Counter, defaultdict
from pathlib import Path

SCHEMA = "handwriting-legibility-audit/1"
REFERENCE_DPI = 96.0
MAX_IMAGE_SIDE = 20000
MAX_IMAGE_PIXELS = 60_000_000

THRESHOLD_UNITS = {
    "ink_luminance": "gray level 0-255 (pixel is ink when darker than this value)",
    "small_word_height_ratio": "ratio of word body height to neighbor median",
    "min_line_words": "words per line with measured height",
    "min_word_gap": "reference unit, 1/96 inch",
    "min_line_gap": "reference unit, 1/96 inch",
    "edge_margin": "reference unit, 1/96 inch",
    "noise_max_area": "square reference unit, (1/96 inch)^2",
    "sharp_width_ratio": "ratio between adjacent horizontal ink runs",
}

DEFAULT_THRESHOLDS = {
    "ink_luminance": 150.0,
    "small_word_height_ratio": 0.70,
    "min_line_words": 3,
    "min_word_gap": 2.0,
    "min_line_gap": 2.0,
    "edge_margin": 2.0,
    "noise_max_area": 4.0,
    "sharp_width_ratio": 3.0,
}


class AuditError(Exception):
    """Input or environment problem that prevents the audit."""

    def __init__(self, errors):
        if isinstance(errors, str):
            errors = [{"code": "invalid_manifest", "message": errors}]
        normalized = []
        for error in errors:
            entry = dict(error)
            entry.setdefault("severity", "error")
            normalized.append(entry)
        self.errors = normalized
        super().__init__("; ".join(entry["message"] for entry in normalized))


def _error(code, message, **context):
    entry = {"severity": "error", "code": code, "message": message}
    if context:
        entry["context"] = context
    return entry


def _round(value, digits=2):
    if value is None:
        return None
    result = round(float(value), digits)
    return 0.0 if result == 0 else result


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if not math.isfinite(value):
        return None
    return value


def _clean_number(value):
    value = float(value)
    if value.is_integer():
        return int(value)
    return round(value, 4)


def _pillow():
    try:
        from PIL import Image, ImageDraw
    except ImportError as exc:  # pragma: no cover - exercised through monkeypatch
        raise AuditError([_error(
            "pillow_missing",
            "Для аудита нужна библиотека Pillow. Установите её в окружение проекта: pip install Pillow.")]) from exc
    return Image, ImageDraw


def _bbox(value, label, errors):
    if not isinstance(value, (list, tuple)) or len(value) != 4:
        errors.append(_error("invalid_bbox", f"{label}: bbox должен содержать четыре числа", field=label))
        return None
    numbers = [_number(item) for item in value]
    if any(number is None for number in numbers):
        errors.append(_error("invalid_bbox", f"{label}: bbox содержит нечисловые или бесконечные значения",
                             field=label))
        return None
    x0, y0, x1, y1 = numbers
    if x1 <= x0 or y1 <= y0:
        errors.append(_error("invalid_bbox",
                             f"{label}: bbox должен иметь x1 > x0 и y1 > y0, получено {list(numbers)}",
                             field=label))
        return None
    return [_clean_number(number) for number in numbers]


def _validate_thresholds(raw, errors, label="thresholds"):
    thresholds = {}
    if not isinstance(raw, dict):
        errors.append(_error("invalid_threshold", f"{label}: ожидается JSON-объект"))
        return thresholds
    for key, value in raw.items():
        if key not in DEFAULT_THRESHOLDS:
            errors.append(_error("invalid_threshold", f"{label}.{key}: неизвестный параметр"))
            continue
        number = _number(value)
        if number is None:
            errors.append(_error("invalid_threshold", f"{label}.{key}: ожидается число"))
            continue
        valid = True
        if key == "ink_luminance":
            valid = 0 <= number <= 255
        elif key == "min_line_words":
            valid = float(number).is_integer() and number >= 2
        elif key == "sharp_width_ratio":
            valid = number > 1
        elif key == "noise_max_area":
            valid = number >= 0
        else:
            valid = number > 0
        if not valid:
            errors.append(_error("invalid_threshold", f"{label}.{key}: значение {value} вне допустимого диапазона"))
            continue
        thresholds[key] = int(number) if key == "min_line_words" else float(number)
    return thresholds


def _resolve_image(base, image, label, errors):
    relative = Path(image.replace("\\", "/")) if isinstance(image, str) else None
    if relative is None or not str(image).strip():
        errors.append(_error("missing_field", f"{label}.image: укажите путь к PNG", field=label))
        return None
    if relative.is_absolute():
        errors.append(_error("path_outside_manifest",
                             f"{label}.image: путь {image!r} должен быть относительным путём внутри каталога манифеста",
                             field=label))
        return None
    resolved = (base / relative).resolve()
    try:
        resolved.relative_to(base)
    except ValueError:
        errors.append(_error("path_outside_manifest",
                             f"{label}.image: путь {image!r} выходит за каталог манифеста", field=label))
        return None
    return resolved


def _validate_manifest(manifest_path, overrides):
    path = Path(manifest_path)
    if not path.is_file():
        raise AuditError([_error("manifest_missing", f"Манифест не найден: {path}")])
    try:
        raw_text = path.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise AuditError([_error("manifest_unreadable", f"Не удалось прочитать манифест {path}: {exc}")]) from exc
    except UnicodeDecodeError as exc:
        raise AuditError([_error("invalid_manifest", f"Манифест {path} должен быть в UTF-8: {exc}")]) from exc
    try:
        data = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise AuditError([_error("invalid_manifest",
                                 f"Манифест {path} не является корректным JSON: строка {exc.lineno}, {exc.msg}")]) from exc
    if not isinstance(data, dict):
        raise AuditError([_error("invalid_manifest", "Манифест должен быть JSON-объектом")])

    errors = []
    thresholds = dict(DEFAULT_THRESHOLDS)
    if "thresholds" in data:
        thresholds.update(_validate_thresholds(data["thresholds"], errors, "thresholds"))
    if overrides is not None:
        thresholds.update(_validate_thresholds(overrides, errors, "thresholds override"))
    if errors:
        raise AuditError(errors)

    base = path.resolve().parent
    raw_pages = data.get("pages")
    if not isinstance(raw_pages, list) or not raw_pages:
        raise AuditError([_error("invalid_manifest", "Манифест должен содержать непустой список pages")])

    page_ids, line_ids, word_ids = set(), set(), set()
    pages = []
    for page_index, raw_page in enumerate(raw_pages):
        prefix = f"pages[{page_index}]"
        if not isinstance(raw_page, dict):
            errors.append(_error("invalid_manifest", f"{prefix}: ожидается объект"))
            continue
        page_id = raw_page.get("id")
        if not isinstance(page_id, str) or not page_id.strip():
            errors.append(_error("missing_field", f"{prefix}.id: укажите непустой ID страницы", field=f"{prefix}.id"))
            page_id = None
        elif page_id in page_ids:
            errors.append(_error("duplicate_id", f"{prefix}.id: ID страницы {page_id!r} уже используется",
                                 field=f"{prefix}.id"))
        else:
            page_ids.add(page_id)

        raw_image = raw_page.get("image")
        image_path = _resolve_image(base, raw_image, prefix, errors) if raw_image is not None else None
        if raw_image is None:
            errors.append(_error("missing_field", f"{prefix}.image: укажите путь к PNG", field=f"{prefix}.image"))

        has_dpi, has_scale = "dpi" in raw_page, "scale" in raw_page
        dpi = scale = None
        if has_dpi == has_scale:
            errors.append(_error("invalid_scale",
                                 f"{prefix}: укажите ровно одно из полей dpi или scale"))
        elif has_dpi:
            value = _number(raw_page["dpi"])
            if value is None or value <= 0:
                errors.append(_error("invalid_scale", f"{prefix}.dpi: ожидается положительное число"))
            else:
                dpi = float(value)
                scale = dpi / REFERENCE_DPI
        else:
            value = _number(raw_page["scale"])
            if value is None or value <= 0:
                errors.append(_error("invalid_scale", f"{prefix}.scale: ожидается положительное число"))
            else:
                scale = float(value)
                dpi = scale * REFERENCE_DPI

        raw_lines = raw_page.get("lines", [])
        if not isinstance(raw_lines, list):
            errors.append(_error("invalid_manifest", f"{prefix}.lines: ожидается список"))
            raw_lines = []

        page_lines = []
        page_line_ids = set()
        for line_index, raw_line in enumerate(raw_lines):
            line_prefix = f"{prefix}.lines[{line_index}]"
            if not isinstance(raw_line, dict):
                errors.append(_error("invalid_manifest", f"{line_prefix}: ожидается объект"))
                continue
            line_id = raw_line.get("id")
            if not isinstance(line_id, str) or not line_id.strip():
                errors.append(_error("missing_field", f"{line_prefix}.id: укажите непустой ID строки",
                                     field=f"{line_prefix}.id"))
                line_id = None
            elif line_id in line_ids:
                errors.append(_error("duplicate_id", f"{line_prefix}.id: ID строки {line_id!r} уже используется",
                                     field=f"{line_prefix}.id"))
            else:
                line_ids.add(line_id)
            line_bbox = _bbox(raw_line.get("bbox"), f"{line_prefix}.bbox", errors)
            line = {"id": line_id, "bbox": line_bbox, "words": [], "_container": line_id}
            page_lines.append(line)
            if line_id is not None:
                page_line_ids.add(line_id)

        pending_words = []
        for line_index, raw_line in enumerate(raw_lines):
            if isinstance(raw_line, dict) and isinstance(raw_line.get("words", []), list):
                for word_index, raw_word in enumerate(raw_line.get("words", [])):
                    word_prefix = f"{prefix}.lines[{line_index}].words[{word_index}]"
                    pending_words.append((raw_line.get("id"), word_prefix, raw_word))
            elif isinstance(raw_line, dict) and "words" in raw_line:
                errors.append(_error("invalid_manifest",
                                     f"{prefix}.lines[{line_index}].words: ожидается список"))
        if "words" in raw_page:
            if isinstance(raw_page.get("words"), list):
                for word_index, raw_word in enumerate(raw_page["words"]):
                    pending_words.append((None, f"{prefix}.words[{word_index}]", raw_word))
            else:
                errors.append(_error("invalid_manifest", f"{prefix}.words: ожидается список"))

        for container_line, word_prefix, raw_word in pending_words:
            if not isinstance(raw_word, dict):
                errors.append(_error("invalid_manifest", f"{word_prefix}: ожидается объект"))
                continue
            word_id = raw_word.get("id")
            if not isinstance(word_id, str) or not word_id.strip():
                errors.append(_error("missing_field", f"{word_prefix}.id: укажите непустой ID слова",
                                     field=f"{word_prefix}.id"))
                word_id = None
            elif word_id in word_ids:
                errors.append(_error("duplicate_id", f"{word_prefix}.id: ID слова {word_id!r} уже используется",
                                     field=f"{word_prefix}.id"))
            else:
                word_ids.add(word_id)
            line_ref = raw_word.get("line")
            if not isinstance(line_ref, str) or not line_ref.strip():
                errors.append(_error("missing_field", f"{word_prefix}.line: укажите ID строки",
                                     field=f"{word_prefix}.line"))
                line_ref = None
            elif line_ref not in page_line_ids:
                errors.append(_error("unknown_line",
                                     f"{word_prefix}.line: строка {line_ref!r} не найдена на странице",
                                     field=f"{word_prefix}.line"))
            elif container_line is not None and line_ref != container_line:
                errors.append(_error("line_mismatch",
                                     f"{word_prefix}.line: слово размещено в строке {container_line!r}, "
                                     f"а указана строка {line_ref!r}", field=f"{word_prefix}.line"))
            word_bbox = _bbox(raw_word.get("bbox"), f"{word_prefix}.bbox", errors)
            text = raw_word.get("text")
            if text is not None and not isinstance(text, str):
                errors.append(_error("invalid_field", f"{word_prefix}.text: ожидается строка",
                                     field=f"{word_prefix}.text"))
                text = None
            line_obj = next((line for line in page_lines if line["id"] == line_ref), None)
            if line_obj is not None and word_id is not None and word_bbox is not None:
                line_obj["words"].append({"id": word_id, "line": line_ref, "bbox": word_bbox, "text": text})

        pages.append({"id": page_id, "image": raw_image, "image_path": image_path,
                      "dpi": dpi, "scale": scale, "lines": page_lines})

    if errors:
        raise AuditError(errors)
    return pages, thresholds


def _preflight_images(pages):
    Image, _ = _pillow()
    errors = []
    for page_index, page in enumerate(pages):
        path = page["image_path"]
        if path is None:
            continue
        if not path.is_file():
            errors.append(_error("missing_file", f"Изображение страницы {page_index} не найдено: {page['image']}",
                                 page_id=page["id"], image=page["image"]))
            continue
        try:
            with Image.open(path) as image:
                if image.format != "PNG":
                    errors.append(_error("invalid_image",
                                         f"Страница {page['id']}: ожидается PNG, получен {image.format}",
                                         page_id=page["id"]))
                    continue
                width, height = image.size
                if width <= 0 or height <= 0:
                    errors.append(_error("invalid_image", f"Страница {page['id']}: пустое изображение",
                                         page_id=page["id"]))
                    continue
                if (width > MAX_IMAGE_SIDE or height > MAX_IMAGE_SIDE
                        or width * height > MAX_IMAGE_PIXELS):
                    errors.append(_error(
                        "image_too_large",
                        f"Страница {page['id']}: размер {width}x{height} превышает лимит "
                        f"{MAX_IMAGE_SIDE} px по стороне и {MAX_IMAGE_PIXELS} пикселей всего",
                        page_id=page["id"]))
                    continue
                image.load()
        except AuditError:
            raise
        except Exception as exc:  # Pillow raises several exception types for broken files
            errors.append(_error("invalid_image", f"Страница {page['id']}: не удалось открыть PNG ({exc})",
                                 page_id=page["id"]))
    if errors:
        raise AuditError(errors)


def _clip_box(box, width, height):
    x0 = max(0, int(math.floor(box[0])))
    y0 = max(0, int(math.floor(box[1])))
    x1 = min(width, int(math.ceil(box[2])))
    y1 = min(height, int(math.ceil(box[3])))
    if x1 <= x0 or y1 <= y0:
        return None
    return x0, y0, x1, y1


def _out_of_bounds(box, width, height):
    overflow = max(0.0 - box[0], 0.0 - box[1], box[2] - width, box[3] - height)
    return overflow if overflow > 0 else None


def _region_ink(pixels, box, width, height, luminance):
    clipped = _clip_box(box, width, height)
    if clipped is None:
        return set()
    x0, y0, x1, y1 = clipped
    points = set()
    for y in range(y0, y1):
        for x in range(x0, x1):
            if pixels[x, y] < luminance:
                points.add((x, y))
    return points


def _components(points):
    remaining = set(points)
    result = []
    while remaining:
        start = remaining.pop()
        stack = [start]
        component = {start}
        while stack:
            x, y = stack.pop()
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    if dx == 0 and dy == 0:
                        continue
                    neighbour = (x + dx, y + dy)
                    if neighbour in remaining:
                        remaining.remove(neighbour)
                        component.add(neighbour)
                        stack.append(neighbour)
        result.append(component)
    return result


def _filtered_ink(points, noise_area):
    return [component for component in _components(points) if len(component) > noise_area]


def _count_region_ink(pixels, box, width, height, luminance, noise_area):
    kept = _filtered_ink(_region_ink(pixels, box, width, height, luminance), noise_area)
    return sum(len(component) for component in kept)


def _adjacent_pairs(first, second):
    if len(first) > len(second):
        first, second = second, first
    for x, y in first:
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                if dx == 0 and dy == 0:
                    continue
                if (x + dx, y + dy) in second:
                    return True
    return False


def _median(values):
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) / 2.0


def _finding(page_id, area_kind, area_ids, code, message, measured, measured_unit,
             threshold=None, threshold_unit=None, context=None):
    entry = {
        "severity": "warning",
        "code": code,
        "page_id": page_id,
        "area_kind": area_kind,
        "area_ids": list(area_ids),
        "message": message,
        "measured": {"value": _round(measured), "unit": measured_unit},
    }
    if threshold is not None:
        entry["threshold"] = {"value": _round(threshold), "unit": threshold_unit}
    if context:
        entry["context"] = context
    return entry


def _word_analysis(pixels, width, height, word, scale, thresholds, luminance, noise_area):
    bbox = word["bbox"]
    metrics = {
        "id": word["id"],
        "line_id": word["line"],
        "bbox": bbox,
        "ink_bbox": None,
        "ink_pixels": 0,
        "raw_ink_height_px": None,
        "raw_ink_width_px": None,
        "body_height_px": None,
        "body_top_px": None,
        "body_bottom_px": None,
        "height_ratio": None,
        "height_status": "insufficient_data",
        "components": 0,
        "small_components": 0,
        "noise_components": 0,
        "run_width_median_px": None,
        "sharp_width_jumps": 0,
    }
    if word.get("text") is not None:
        metrics["text"] = word["text"]
    clipped = _clip_box(bbox, width, height)
    if clipped is None:
        return metrics, set(), []

    raw_points = _region_ink(pixels, bbox, width, height, luminance)
    raw_components = _components(raw_points)
    kept = [component for component in raw_components if len(component) > noise_area]
    ink = set()
    for component in kept:
        ink |= component
    metrics["noise_components"] = len(raw_components) - len(kept)
    metrics["components"] = len(kept)
    metrics["ink_pixels"] = len(ink)
    findings = []
    if not ink:
        if _out_of_bounds(bbox, width, height) is None:
            findings.append(_finding(
                None, "word", [word["id"]], "empty_word_area",
                "В области слова нет чернил после отсева шумовых компонентов.",
                0, "pixels", noise_area, "pixels",
                {"noise_max_area_px": _round(noise_area)}))
        return metrics, ink, findings

    xs = [point[0] for point in ink]
    ys = [point[1] for point in ink]
    ink_left, ink_right = min(xs), max(xs) + 1
    ink_top, ink_bottom = min(ys), max(ys) + 1
    raw_height = ink_bottom - ink_top
    raw_width = ink_right - ink_left
    metrics["ink_bbox"] = [ink_left, ink_top, ink_right, ink_bottom]
    metrics["raw_ink_height_px"] = _round(raw_height)
    metrics["raw_ink_width_px"] = _round(raw_width)

    largest = max(len(component) for component in kept)
    body_components = []
    for component in kept:
        comp_xs = [point[0] for point in component]
        comp_ys = [point[1] for point in component]
        comp_width = max(comp_xs) - min(comp_xs) + 1
        comp_height = max(comp_ys) - min(comp_ys) + 1
        is_small_mark = (len(component) <= max(noise_area, 0.15 * largest)
                         and comp_height <= 0.35 * raw_height
                         and comp_width <= 0.35 * raw_width)
        if not is_small_mark:
            body_components.append(component)
    if not body_components:
        body_components = kept
    metrics["small_components"] = len(kept) - len(body_components)
    body_points = set()
    for component in body_components:
        body_points |= component
    row_counts = Counter(point[1] for point in body_points)
    peak = max(row_counts.values())
    row_cutoff = max(1.0, 0.4 * peak)
    body_rows = [y for y, count in row_counts.items() if count >= row_cutoff]
    body_top, body_bottom = min(body_rows), max(body_rows)
    metrics["body_top_px"] = body_top
    metrics["body_bottom_px"] = body_bottom
    metrics["body_height_px"] = _round(body_bottom - body_top + 1)

    by_row = defaultdict(list)
    for x, y in body_points:
        by_row[y].append(x)
    runs = []
    sharp = 0
    ratio_limit = thresholds["sharp_width_ratio"]
    for y in sorted(by_row):
        row_xs = sorted(by_row[y])
        row_runs = []
        start = previous = row_xs[0]
        for x in row_xs[1:]:
            if x == previous + 1:
                previous = x
            else:
                row_runs.append(previous - start + 1)
                start = previous = x
        row_runs.append(previous - start + 1)
        runs.extend(row_runs)
        for first, second in zip(row_runs, row_runs[1:]):
            if min(first, second) > 0 and max(first, second) / min(first, second) >= ratio_limit:
                sharp += 1
    metrics["run_width_median_px"] = _round(_median(runs)) if runs else None
    metrics["sharp_width_jumps"] = sharp
    return metrics, ink, findings


class _Auditor:
    def __init__(self, thresholds):
        self.thresholds = thresholds

    def page(self, page, page_index, protected, output_dir):
        Image, ImageDraw = _pillow()
        thresholds = self.thresholds
        luminance = thresholds["ink_luminance"]
        scale = page["scale"]
        noise_area = thresholds["noise_max_area"] * scale * scale
        min_word_gap_px = thresholds["min_word_gap"] * scale
        min_line_gap_px = thresholds["min_line_gap"] * scale
        edge_margin_px = thresholds["edge_margin"] * scale
        min_line_words = thresholds["min_line_words"]

        with Image.open(page["image_path"]) as source:
            gray = source.convert("L")
        width, height = gray.size
        pixels = gray.load()
        findings = []

        line_reports = []
        ink_by_word = {}
        for line in page["lines"]:
            line_findings = []
            overflow = _out_of_bounds(line["bbox"], width, height)
            if overflow is not None:
                line_findings.append(_finding(
                    page["id"], "line", [line["id"]], "area_out_of_bounds",
                    "Область строки выходит за границы изображения.",
                    overflow, "px", 0, "px",
                    {"bbox": line["bbox"], "image_width": width, "image_height": height}))
            word_reports = []
            for word in line["words"]:
                word_overflow = _out_of_bounds(word["bbox"], width, height)
                if word_overflow is not None:
                    line_findings.append(_finding(
                        page["id"], "word", [word["id"]], "area_out_of_bounds",
                        "Область слова выходит за границы изображения.",
                        word_overflow, "px", 0, "px",
                        {"bbox": word["bbox"], "image_width": width, "image_height": height}))
                metrics, ink, word_findings = _word_analysis(
                    pixels, width, height, word, scale, thresholds, luminance, noise_area)
                for finding in word_findings:
                    finding["page_id"] = page["id"]
                line_findings.extend(word_findings)
                ink_by_word[word["id"]] = ink
                word_reports.append(metrics)
            line_reports.append({"id": line["id"], "bbox": line["bbox"],
                                 "height_status": "insufficient_data", "words": word_reports,
                                 "_findings": line_findings})

        # Word height comparison inside each line.
        ratio_threshold = thresholds["small_word_height_ratio"]
        for line, line_report in zip(page["lines"], line_reports, strict=True):
            measured = [word for word in line_report["words"] if word["body_height_px"] is not None]
            if len(measured) >= min_line_words:
                line_report["height_status"] = "ok"
                heights = [word["body_height_px"] for word in measured]
                for word in measured:
                    others = [height for height in heights if height is not None]
                    others.remove(word["body_height_px"])
                    median = _median(others)
                    ratio = word["body_height_px"] / median if median > 0 else None
                    word["height_status"] = "ok"
                    word["height_ratio"] = _round(ratio, 4)
                    if ratio is not None and ratio < ratio_threshold:
                        line_report["_findings"].append(_finding(
                            page["id"], "word", [word["id"]], "small_word_height",
                            "Высота слова заметно меньше медианы соседних слов строки. "
                            "Проверьте слово вручную: точки и нижние выносы учтены приблизительно.",
                            word["body_height_px"], "px", ratio_threshold, "ratio",
                            {"neighbor_median_px": _round(median), "ratio": _round(ratio, 4)}))
            else:
                for word in line_report["words"]:
                    word["height_status"] = "insufficient_data"

        # Word gaps inside each line.
        for line, line_report in zip(page["lines"], line_reports, strict=True):
            metrics_by_id = {word["id"]: word for word in line_report["words"]}
            ordered = sorted(line["words"], key=lambda word: (
                metrics_by_id[word["id"]]["ink_bbox"][0]
                if metrics_by_id[word["id"]]["ink_bbox"] is not None else word["bbox"][0]))
            gaps = []
            for first_word, second_word in zip(ordered, ordered[1:], strict=False):
                first_ink = ink_by_word[first_word["id"]]
                second_ink = ink_by_word[second_word["id"]]
                first_geo = metrics_by_id[first_word["id"]]["ink_bbox"]
                second_geo = metrics_by_id[second_word["id"]]["ink_bbox"]
                if not first_ink or not second_ink or first_geo is None or second_geo is None:
                    continue
                gap = second_geo[0] - first_geo[2]
                gaps.append({"words": [first_word["id"], second_word["id"]],
                             "gap_px": _round(gap) if gap >= 0 else None})
                first_box, second_box = first_word["bbox"], second_word["bbox"]
                boxes_overlap = (first_box[0] < second_box[2] and second_box[0] < first_box[2]
                                 and first_box[1] < second_box[3] and second_box[1] < first_box[3])
                shared = len(first_ink & second_ink) if boxes_overlap else 0
                touching = (not shared and boxes_overlap
                            and _adjacent_pairs(first_ink, second_ink))
                if shared or touching:
                    line_report["_findings"].append(_finding(
                        page["id"], "word", [first_word["id"], second_word["id"]], "word_ink_overlap",
                        "Штрихи соседних слов пересекаются или касаются в общих чернильных пикселях.",
                        shared, "pixels", 0, "pixels",
                        {"shared_pixels": shared, "touching": bool(touching),
                         "boxes_overlap": boxes_overlap}))
                    continue
                if gap >= 0:
                    if gap < min_word_gap_px:
                        line_report["_findings"].append(_finding(
                            page["id"], "word", [first_word["id"], second_word["id"]],
                            "small_word_gap",
                            "Интервал между чернильными границами соседних слов меньше порога.",
                            gap, "px", min_word_gap_px, "px",
                            {"gap_px": _round(gap)}))
                elif boxes_overlap:
                    line_report["_findings"].append(_finding(
                        page["id"], "word", [first_word["id"], second_word["id"]],
                        "word_box_overlap",
                        "Прямоугольники слов пересекаются, но общих чернил не найдено. "
                        "Пересечение штрихов не подтверждено, проверьте разметку вручную.",
                        0, "px", 0, "px",
                        {"boxes_overlap": True, "ink_overlap_pixels": 0}))
                if boxes_overlap and gap >= 0:
                    overlap_width = min(first_box[2], second_box[2]) - max(first_box[0], second_box[0])
                    line_report["_findings"].append(_finding(
                        page["id"], "word", [first_word["id"], second_word["id"]],
                        "word_box_overlap",
                        "Прямоугольники слов пересекаются, но общих чернил не найдено. "
                        "Пересечение штрихов не подтверждено, проверьте разметку вручную.",
                        max(0, overlap_width), "px", 0, "px",
                        {"boxes_overlap": True, "ink_overlap_pixels": 0}))
            line_report["gaps"] = gaps

        # Line gaps and ink between lines.
        ordered_lines = sorted(line_reports, key=lambda item: item["bbox"][1])
        box_by_line = {line["id"]: line["bbox"] for line in page["lines"]}
        for first, second in zip(ordered_lines, ordered_lines[1:], strict=False):
            first_box = box_by_line[first["id"]]
            second_box = box_by_line[second["id"]]
            overlap_x = min(first_box[2], second_box[2]) - max(first_box[0], second_box[0])
            overlap_y = min(first_box[3], second_box[3]) - max(first_box[1], second_box[1])
            boxes_overlap = overlap_x > 0 and overlap_y > 0
            if boxes_overlap:
                intersection = [max(first_box[0], second_box[0]), max(first_box[1], second_box[1]),
                                min(first_box[2], second_box[2]), min(first_box[3], second_box[3])]
                shared = _count_region_ink(pixels, intersection, width, height, luminance, noise_area)
                if shared > 0:
                    first["_findings"].append(_finding(
                        page["id"], "line", [first["id"], second["id"]], "line_overlap",
                        "Области соседних строк пересекаются, и в пересечении есть чернила. "
                        "Строки могут наезжать друг на друга или разметка неоднозначна.",
                        shared, "pixels", 0, "pixels",
                        {"overlap_bbox": intersection, "overlap_height_px": _round(overlap_y)}))
                else:
                    first["_findings"].append(_finding(
                        page["id"], "line", [first["id"], second["id"]], "line_box_overlap",
                        "Области соседних строк пересекаются, но чернил в пересечении нет. "
                        "Разметка неоднозначна, пересечение штрихов не подтверждено.",
                        overlap_y, "px", 0, "px",
                        {"overlap_bbox": intersection, "overlap_height_px": _round(overlap_y)}))
                continue
            if second_box[1] < first_box[3]:
                continue
            gap = second_box[1] - first_box[3]
            if gap < min_line_gap_px:
                first["_findings"].append(_finding(
                    page["id"], "line", [first["id"], second["id"]], "small_line_gap",
                    "Расстояние между областями соседних строк меньше порога.",
                    gap, "px", min_line_gap_px, "px", {"gap_px": _round(gap)}))
            band = [min(first_box[0], second_box[0]), first_box[3],
                    max(first_box[2], second_box[2]), second_box[1]]
            ink_between = _count_region_ink(pixels, band, width, height, luminance, noise_area)
            if ink_between > 0:
                first["_findings"].append(_finding(
                    page["id"], "line", [first["id"], second["id"]], "ink_between_lines",
                    "В промежутке между областями соседних строк есть чернила вне разметки.",
                    ink_between, "pixels", 0, "pixels",
                    {"band_bbox": band}))

        # Page edges.
        band_px = int(math.ceil(edge_margin_px))
        if band_px > 0:
            bands = [
                ("top", [0, 0, width, min(height, band_px)]),
                ("bottom", [0, max(0, height - band_px), width, height]),
                ("left", [0, 0, min(width, band_px), height]),
                ("right", [max(0, width - band_px), 0, width, height]),
            ]
            band_points = set()
            for _, box in bands:
                band_points |= _region_ink(pixels, box, width, height, luminance)
            kept = _filtered_ink(band_points, noise_area)
            if kept:
                edge_points = set()
                for component in kept:
                    edge_points |= component
                order = ("top", "bottom", "left", "right")
                edges = []
                for name in order:
                    if name == "top" and any(y < band_px for _, y in edge_points):
                        edges.append(name)
                    elif name == "bottom" and any(y >= height - band_px for _, y in edge_points):
                        edges.append(name)
                    elif name == "left" and any(x < band_px for x, _ in edge_points):
                        edges.append(name)
                    elif name == "right" and any(x >= width - band_px for x, _ in edge_points):
                        edges.append(name)
                findings.append(_finding(
                    page["id"], "page", [page["id"]], "ink_at_page_edge",
                    "Чернила касаются края страницы. Проверьте, не обрезан ли штрих.",
                    len(edge_points), "pixels", 0, "pixels",
                    {"edges": edges, "margin_px": _round(edge_margin_px)}))

        for line_report in line_reports:
            findings.extend(line_report.pop("_findings"))
        findings.sort(key=lambda item: (item["code"], item["area_kind"], item["area_ids"]))
        overlay_name = self._overlay(page, page_index, findings, output_dir, protected, width, height)
        page_report = {
            "id": page["id"],
            "image": page["image"],
            "width": width,
            "height": height,
            "dpi": _round(page["dpi"], 3),
            "scale": _round(scale, 6),
            "overlay": overlay_name,
            "lines": line_reports,
            "findings": findings,
        }
        return page_report

    def _overlay(self, page, page_index, findings, output_dir, protected, width, height):
        Image, ImageDraw = _pillow()
        with Image.open(page["image_path"]) as source:
            canvas = source.convert("RGB")
        draw = ImageDraw.Draw(canvas)
        boxes = {}
        for line in page["lines"]:
            boxes[line["id"]] = line["bbox"]
            draw.rectangle([line["bbox"][0], line["bbox"][1], line["bbox"][2] - 1, line["bbox"][3] - 1],
                           outline=(70, 110, 220), width=1)
            for word in line["words"]:
                boxes[word["id"]] = word["bbox"]
                draw.rectangle([word["bbox"][0], word["bbox"][1], word["bbox"][2] - 1, word["bbox"][3] - 1],
                               outline=(60, 150, 90), width=1)
        flagged = set()
        for finding in findings:
            if finding["area_kind"] == "page":
                continue
            flagged.update(finding["area_ids"])
        for area_id in flagged:
            box = boxes.get(area_id)
            if box is None:
                continue
            draw.rectangle([box[0], box[1], box[2] - 1, box[3] - 1], outline=(220, 30, 30), width=3)
        for finding in findings:
            if finding["area_kind"] == "page":
                margin = int(math.ceil(self.thresholds["edge_margin"] * page["scale"]))
                draw.rectangle([0, 0, width - 1, height - 1], outline=(190, 40, 190), width=max(1, margin))
                draw.text((4, 4), finding["code"], fill=(190, 40, 190))
                continue
            box = boxes.get(finding["area_ids"][0])
            if box is None:
                continue
            label = finding["code"]
            text_y = max(0, min(height - 12, int(box[1]) - 12))
            draw.text((max(0, int(box[0])), text_y), label, fill=(200, 20, 20))

        safe = re.sub(r"[^A-Za-z0-9._-]+", "_", page["id"]).strip("._") or "page"
        safe = safe[:40]
        base = f"overlay-{page_index + 1:02d}-{safe}"
        candidate = f"{base}.png"
        if (output_dir / candidate).resolve() in protected:
            candidate = f"audit-{base}.png"
        if (output_dir / candidate).resolve() in protected:
            raise AuditError([_error("output_conflict", "Имя накладки совпадает с входным файлом")])
        canvas.save(output_dir / candidate, format="PNG")
        return candidate


def _threshold_report(thresholds):
    return {key: {"value": thresholds[key], "unit": THRESHOLD_UNITS[key]} for key in DEFAULT_THRESHOLDS}


def _markdown(report):
    lines = ["# Аудит читаемости рукописных страниц", "",
             f"Схема: `{report['schema']}`.", "",
             f"Страниц: {report['summary']['pages']}; предупреждений: {report['summary']['warnings']}; "
             f"ошибок входных данных: {report['summary']['errors']}.", "",
             "## Пороги", "",
             "Геометрические пороги заданы в расчётных единицах (1/96 дюйма). "
             "Порог в пикселях равен значению, умноженному на `scale` страницы.", ""]
    for key, info in report["thresholds"].items():
        lines.append(f"- `{key}` = {info['value']} ({info['unit']})")
    lines += ["", "## Страницы", ""]
    for page in report["pages"]:
        lines.append(f"### Страница `{page['id']}` ({page['image']})")
        lines.append("")
        lines.append(f"Размер: {page['width']}×{page['height']} px; DPI: {page['dpi']}; scale: {page['scale']}. "
                     f"Накладка: `{page['overlay']}`.")
        lines.append("")
        insufficient = [line["id"] for line in page["lines"] if line["height_status"] != "ok"]
        if insufficient:
            lines.append("Недостаточно данных для сравнения высот слов в строках: "
                         + ", ".join(f"`{line_id}`" for line_id in insufficient) + ".")
            lines.append("")
        if not page["findings"]:
            lines.append("Дефектов не найдено.")
            lines.append("")
            continue
        lines.append("| Код | Важность | Область | Измерено | Порог | Сообщение |")
        lines.append("|---|---|---|---:|---:|---|")
        for finding in page["findings"]:
            measured = finding["measured"]
            measured_text = f"{measured['value']} {measured['unit']}"
            if "threshold" in finding:
                threshold = finding["threshold"]
                threshold_text = f"{threshold['value']} {threshold['unit']}"
            else:
                threshold_text = "—"
            message = finding["message"].replace("|", "\\|")
            lines.append(f"| `{finding['code']}` | {finding['severity']} | "
                         f"{finding['area_kind']}: {', '.join(finding['area_ids'])} | "
                         f"{measured_text} | {threshold_text} | {message} |")
        lines.append("")
    lines += ["## Ограничения", "",
              "- Метрики служат для отбора мест на ручной просмотр и не доказывают разборчивость, "
              "авторство или качество почерка.",
              "- Высота слова сравнивается с медианой соседних слов строки. Точки и нижние выносы "
              "отделяются приближённо: мелкие изолированные компоненты отбрасываются, строки с малой "
              "плотностью чернил не входят в основную высоту. Для строки с недостатком слов результат — "
              "«недостаточно данных».",
              "- Пересечение прямоугольников не считается пересечением штрихов: для этого проверяются "
              "общие чернильные пиксели. Пересечение разметки без чернил показывается отдельно.",
              "- OCR не используется; правильность текста проверяет человек.",
              "- Порог яркости и шумовой порог зависят от сканирования; при смене DPI геометрические "
              "пороги пересчитываются через scale.", ""]
    return "\n".join(lines)


def write_invalid_report(manifest_path, output_dir, errors):
    """Write a minimal error report when the manifest is invalid (best effort)."""
    try:
        output = Path(output_dir)
        output.mkdir(parents=True, exist_ok=True)
        protected = {Path(manifest_path).resolve()}
        report_json = output / "report.json"
        report_md = output / "report.md"
        data = {"schema": SCHEMA, "status": "invalid", "pages": [], "warnings": [],
                "errors": errors, "summary": {"pages": 0, "warnings": 0, "errors": len(errors)}}
        if report_json.resolve() not in protected:
            report_json.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                                   encoding="utf-8")
        if report_md.resolve() not in protected:
            text = ["# Аудит читаемости: ошибка входных данных", "",
                    f"Схема: `{SCHEMA}`. Манифест не прошёл проверку.", ""]
            for error in errors:
                text.append(f"- **{error.get('severity', 'error')}** `{error.get('code')}`: "
                            f"{error.get('message')}")
            report_md.write_text("\n".join(text) + "\n", encoding="utf-8")
        return True
    except OSError:
        return False


def run_audit(manifest_path, output_dir, thresholds=None):
    """Audit pages from a manifest and write report.json, report.md and overlays."""
    pages, resolved_thresholds = _validate_manifest(manifest_path, thresholds)
    _preflight_images(pages)
    output = Path(output_dir)
    protected = {Path(manifest_path).resolve()} | {page["image_path"] for page in pages}
    for name in ("report.json", "report.md"):
        if (output / name).resolve() in protected:
            raise AuditError([_error("output_conflict",
                                     f"Выходной файл {name} совпадает с входным файлом; выберите другой каталог")])
    try:
        output.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise AuditError([_error("output_error", f"Не удалось создать каталог вывода {output}: {exc}")]) from exc

    auditor = _Auditor(resolved_thresholds)
    page_reports = []
    for index, page in enumerate(pages):
        page_reports.append(auditor.page(page, index, protected, output))
    warnings = sum(len(page["findings"]) for page in page_reports)
    report = {
        "schema": SCHEMA,
        "status": "ok",
        "thresholds": _threshold_report(resolved_thresholds),
        "pages": page_reports,
        "summary": {"pages": len(page_reports), "warnings": warnings, "errors": 0},
    }
    (output / "report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (output / "report.md").write_text(_markdown(report), encoding="utf-8")
    return report
