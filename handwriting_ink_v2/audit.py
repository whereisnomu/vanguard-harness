"""Opt-in audit of rendered handwriting."""

from collections.abc import Mapping
from difflib import SequenceMatcher
from io import BytesIO
from pathlib import Path
import subprocess
import re
import unicodedata

from vanguard.ink_legibility_audit import run_audit as _audit_layout


class Tesseract:
    """A caller-approved local Tesseract executable; never searched for or installed."""

    def __init__(self, executable, language="eng"):
        if not isinstance(language, str) or not re.fullmatch(r"[a-zA-Z0-9_]+(?:\+[a-zA-Z0-9_]+)*", language):
            raise ValueError("Invalid local OCR language code")
        self.language = language
        path = Path(executable)
        if not path.is_absolute():
            raise ValueError("Tesseract requires an explicitly approved absolute executable path")
        self.executable = _local_path(path)
        if self.executable.suffix.lower() not in ("", ".exe"):
            raise ValueError("Tesseract requires a native executable, not a script")

    def __call__(self, image):
        if not self.executable.is_file():
            raise FileNotFoundError("Tesseract executable is unavailable")
        with BytesIO() as data:
            image.save(data, format="PNG")
            result = subprocess.run(
                [str(self.executable), "stdin", "stdout", "-l", self.language, "--psm", "7"],
                input=data.getvalue(), capture_output=True, check=True, timeout=15,
                cwd=self.executable.parent,
            )
        return result.stdout.decode("utf-8")


def _local_path(path):
    path = Path(path)
    if path.anchor.startswith(("//", "\\\\")):
        raise ValueError("audit paths must be local")
    resolved = path.resolve()
    if resolved.anchor.startswith(("//", "\\\\")):
        raise ValueError("audit paths must resolve locally")
    return resolved


def _validate_content(content, label):
    if not isinstance(content, Mapping):
        raise ValueError(f"{label} must be a mapping by page ID")
    for page_id, page in content.items():
        if (not isinstance(page_id, str) or not page_id.strip() or not isinstance(page, Mapping)
                or page.keys() - {"text", "math"}):
            raise ValueError(f"{label} pages must map IDs to text and/or math sections")
        for regions in page.values():
            if not isinstance(regions, Mapping) or any(
                not isinstance(key, str) or not key.strip() or not isinstance(value, str) or not value.strip()
                for key, value in regions.items()
            ):
                raise ValueError(f"{label} sections must map nonempty IDs to nonempty strings")


def _text_words(text):
    return unicodedata.normalize("NFC", text).split()


def _compare(expected, observed, kind):
    if expected is None:
        return [{"code": "unexpected", "expected": None, "observed": observed}]
    if observed is None:
        return [{"code": "missing", "expected": expected, "observed": None}]
    if kind == "math":
        if expected.strip() == observed.strip():
            return []
        return [{"code": "structure_changed", "expected": expected, "observed": observed}]
    left, right = _text_words(expected), _text_words(observed)
    codes = {"delete": "missing", "replace": "substituted", "insert": "unexpected"}
    return [{"code": codes[tag], "expected": " ".join(left[i:j]) or None,
             "observed": " ".join(right[k:end]) or None}
            for tag, i, j, k, end in SequenceMatcher(None, left, right, autojunk=False).get_opcodes()
            if tag != "equal"]


def _read_line(image, line, ocr):
    if line is None:
        return "unavailable", None
    x0, y0, x1, y1 = line["bbox"]
    if not (0 <= x0 < x1 <= image.width and 0 <= y0 < y1 <= image.height):
        return "inconclusive", None
    try:
        with image.crop((x0, y0, x1, y1)) as crop:
            text = ocr(crop)
    except (ImportError, FileNotFoundError):
        return "unavailable", None
    except Exception:
        # A selected backend's diagnostics may contain local paths or content.
        return "failed", None
    if not isinstance(text, str) or not _text_words(text):
        return "inconclusive", None
    return "available", text


def run_audit(manifest_path, output_dir, *, expected, render_metadata=None, ocr=None):
    """Return content evidence alongside the legacy PNG layout audit.

    The optional OCR callable receives cropped text lines only and must be local
    and explicitly approved by the caller. Metadata never verifies visible ink.
    """
    manifest_path, output_dir = _local_path(manifest_path), _local_path(output_dir)
    if ocr is not None and not callable(ocr):
        raise ValueError("ocr must be an explicitly selected local backend callable")
    _validate_content(expected, "expected")
    metadata = {} if render_metadata is None else render_metadata
    _validate_content(metadata, "render_metadata")
    layout = _audit_layout(manifest_path, output_dir)
    pages = {page["id"]: page for page in layout["pages"]}
    if (expected.keys() | metadata.keys()) - pages.keys():
        raise ValueError("content references a page not in the layout manifest")

    findings, evidence = [], []

    def record(page_id, kind, region_id, source, status, target, observed):
        comparison = _compare(target, observed, kind) if status == "available" else []
        identity = {"page_id": page_id, "kind": kind, "id": region_id, "source": source}
        evidence.append({**identity, "status": status,
                         "comparison": ("mismatch" if comparison else "match")
                         if status == "available" else "not_checked"})
        findings.extend({**identity, **finding} for finding in comparison)

    for page_id, page in pages.items():
        targets, observations = expected.get(page_id, {}), metadata.get(page_id, {})
        for kind in ("text", "math"):
            target = targets.get(kind, {})
            observed = observations.get(kind)
            # An omitted section is unavailable. An explicit empty section means no items rendered.
            ids = target.keys() | (observed.keys() if observed is not None and kind in targets else set())
            for region_id in sorted(ids):
                record(page_id, kind, region_id, "render_metadata",
                       "available" if observed is not None else "unavailable",
                       target.get(region_id), observed.get(region_id) if observed is not None else None)

        if ocr is not None and targets.get("text"):
            from PIL import Image

            lines = {line["id"]: line for line in page["lines"]}
            image_path = _local_path(manifest_path.parent / page["image"].replace("\\", "/"))
            with Image.open(image_path) as image:
                for region_id, target in sorted(targets["text"].items()):
                    status, observed = _read_line(image, lines.get(region_id), ocr)
                    record(page_id, "text", region_id, "ocr", status, target, observed)

    ocr_states = {check["status"] for check in evidence if check["source"] == "ocr"}
    metadata_states = {check["status"] for check in evidence if check["source"] == "render_metadata"}
    if len(ocr_states) == 1:
        ocr_status = next(iter(ocr_states))
    elif ocr_states:
        ocr_status = "partial"
    else:
        ocr_status = "not_requested" if ocr is None else "not_applicable"
    visual_findings = [{"page_id": page["id"], **finding}
                       for page in layout["pages"] for finding in page["findings"]]
    has_math = any(page.get("math") for page in expected.values())
    correctness = "unverified"
    if findings:
        correctness = "mismatch"
    elif ocr_states == {"available"} and not has_math:
        correctness = "ocr_match"

    return {
        "schema": "handwriting-render-audit/1",
        "correctness": {"status": correctness, "findings": findings},
        "legibility": {"status": "review" if visual_findings else "no_flags", "findings": visual_findings,
                       "manual_review_required": True},
        "evidence": evidence,
        "availability": {
            "render_metadata": sorted(metadata_states) or ["not_applicable"],
            "ocr": {"status": ocr_status},
            "raster_layout": "available",
        },
    }
