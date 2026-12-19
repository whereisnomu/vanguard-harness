"""Local synthetic line benchmark. No model discovery, downloads or subprocesses."""
from dataclasses import dataclass
from hashlib import sha256
from importlib.metadata import PackageNotFoundError, version
from io import BytesIO
import json
import math
from pathlib import Path
import platform
from tempfile import TemporaryDirectory
from time import perf_counter

from .audit import run_audit

SCHEMA = "handwriting-line-benchmark/1"
NEURAL = ("diffink", "graves-rnn", "diffusionpen")
# Fixed evaluation-only strings. No private references are read.
LINES = (
    ("held-01", "ТЕПЛО И РАБОТА"),
    ("held-02", "ЦИКЛ КАРНО"),
    ("held-03", "А = 2 ПРИ Т = 3"),
)
# Simple synthetic 5x7 symbols, used solely to exercise the existing layout.
_BITMAP = {
    "А": "01110 10001 10001 11111 10001 10001 10001",
    "Б": "11111 10000 10000 11110 10001 10001 11110",
    "Е": "11111 10000 10000 11110 10000 10000 11111",
    "И": "10001 10001 10011 10101 11001 10001 10001",
    "К": "10001 10010 10100 11000 10100 10010 10001",
    "Л": "00111 01001 01001 01001 01001 10001 10001",
    "Н": "10001 10001 10001 11111 10001 10001 10001",
    "О": "01110 10001 10001 10001 10001 10001 01110",
    "П": "11111 10001 10001 10001 10001 10001 10001",
    "Р": "11110 10001 10001 11110 10000 10000 10000",
    "Т": "11111 00100 00100 00100 00100 00100 00100",
    "Ц": "10010 10010 10010 10010 10010 11111 00001",
    "=": "00000 00000 11111 00000 11111 00000 00000",
    "2": "01110 10001 00001 00010 00100 01000 11111",
    "3": "11110 00001 00001 01110 00001 00001 11110",
}


@dataclass(frozen=True)
class Artifact:
    """PNG and optional structural metadata, supplied by a trusted local adapter."""
    png: bytes
    rendered_text: str | None = None
    load_seconds: float | None = None


@dataclass(frozen=True)
class LocalRunner:
    """Explicitly approved in-process local callable and its implementation version.

    The caller is responsible for reviewing the callable, its dependencies and
    weights for offline operation. No runner is discovered or imported here.
    """
    version: str
    render: object


def _bank(variant=False):
    bank = {}
    for char, rows in _BITMAP.items():
        paths = []
        for row, bits in enumerate(rows.split()):
            for col, bit in enumerate(bits):
                if bit == "1":
                    x = 5 + col * 8 + (6 - row if variant else 0)
                    y = 18 + row * 8
                    paths.append(f"M{x} {y}h8v8h-8Z")
        bank[char] = [([" ".join(paths)], 54, 75)]
    return bank


def _render_builtin(text, seed, variant):
    from vanguard.handwriting import layout
    from vanguard.ink_png import render_page

    pages = layout({"title": text, "blocks": []}, _bank(variant), seed=seed, size=22)
    if len(pages) != 1:
        raise ValueError("synthetic line unexpectedly wrapped")
    return Artifact(render_page(pages[0], dpi=72), text)


def _environment():
    packages = {}
    for name in ("vanguard-harness", "Pillow", "fonttools", "matplotlib", "torch", "diffusers"):
        try:
            packages[name] = version(name)
        except PackageNotFoundError:
            packages[name] = None
    return {"python": platform.python_version(), "system": platform.system(),
            "machine": platform.machine(), "packages": packages}


def _audit(artifact, text):
    # The audit needs a manifest and PNG. Temporary synthetic files are removed
    # immediately. Metadata is structural evidence, never a visual transcription.
    from PIL import Image, ImageChops
    if not isinstance(artifact, Artifact) or not isinstance(artifact.png, bytes):
        raise ValueError("invalid adapter artifact")
    if len(artifact.png) > 20_000_000:
        raise ValueError("oversized adapter artifact")
    if artifact.load_seconds is not None and (
        type(artifact.load_seconds) not in (int, float)
        or not math.isfinite(artifact.load_seconds) or artifact.load_seconds < 0
    ):
        raise ValueError("invalid load time")
    with Image.open(BytesIO(artifact.png)) as image:
        if image.format != "PNG" or image.width * image.height > 60_000_000:
            raise ValueError("invalid PNG")
        rgb = image.convert("RGB")
    difference = ImageChops.difference(rgb, Image.new("RGB", rgb.size, "white"))
    bbox = difference.getbbox()
    if bbox is None:
        bbox = (1, 1, rgb.width - 1, rgb.height - 1)
    else:
        bbox = (max(0, bbox[0] - 2), max(0, bbox[1] - 2),
                min(rgb.width, bbox[2] + 2), min(rgb.height, bbox[3] + 2))
    with TemporaryDirectory(prefix="ink-benchmark-") as directory:
        root = Path(directory)
        (root / "page.png").write_bytes(artifact.png)
        manifest = {"pages": [{"id": "p1", "image": "page.png", "dpi": 72,
                               "lines": [{"id": "l1", "bbox": list(bbox)}]}]}
        (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        metadata = None if artifact.rendered_text is None else {
            "p1": {"text": {"l1": artifact.rendered_text}}}
        report = run_audit(root / "manifest.json", root / "audit",
                           expected={"p1": {"text": {"l1": text}}}, render_metadata=metadata)
    blank = difference.getbbox() is None
    return {
        "correctness": report["correctness"]["status"],
        "content_findings": len(report["correctness"]["findings"]),
        "legibility": "review" if blank else report["legibility"]["status"],
        "layout_findings": len(report["legibility"]["findings"]),
        "manual_review_required": report["legibility"]["manual_review_required"],
        "ink_bbox_pixels": list(difference.getbbox()) if difference.getbbox() else None,
        "ocr": report["availability"]["ocr"]["status"],
        "metadata": report["availability"]["render_metadata"],
        "blank": blank,
        "quality": "unusable" if blank else "unverified",
        "limitations": ["word_boxes_not_provided", "ocr_not_requested",
                        "visible_content_requires_manual_review"],
    }


def run_benchmark(*, seed=19, runners=None):
    """Compare fixed synthetic lines. Runners must be explicitly supplied.

    A runner receives (text, per_line_seed) and returns Artifact. Timing includes
    rendering only; optional load_seconds is reported separately by the runner.
    Exceptions are recorded without messages, which may contain local paths.
    """
    if type(seed) is not int:
        raise ValueError("seed must be an integer")
    runners = {} if runners is None else dict(runners)
    if set(runners) - set(NEURAL) or any(
        not isinstance(runner, LocalRunner) or not isinstance(runner.version, str)
        or not runner.version.strip() or not callable(runner.render) for runner in runners.values()
    ):
        raise ValueError("runners must be explicitly selected, versioned local callables")
    adapters = {
        "legacy": LocalRunner("layout/1", lambda text, s: _render_builtin(text, s, False)),
        "synthetic": LocalRunner("bitmap-variant/1", lambda text, s: _render_builtin(text, s, True)),
        **runners,
    }
    results = {}
    for candidate in ("legacy", "synthetic", *NEURAL):
        runner = adapters.get(candidate)
        if runner is None:
            results[candidate] = {"status": "unavailable", "reason":
                "No approved local runner and weights configured; no neural measurement.", "lines": []}
            continue
        rows = []
        for line_id, text in LINES:
            line_seed = int.from_bytes(sha256(f"{seed}:{line_id}".encode()).digest()[:4], "big")
            start = perf_counter()
            try:
                artifact = runner.render(text, line_seed)
                elapsed = perf_counter() - start
                metrics = _audit(artifact, text)
                rows.append({"id": line_id, "status": "unusable" if metrics["blank"] else "measured",
                             "seed": line_seed,
                             "render_seconds": elapsed, "load_seconds": artifact.load_seconds,
                             "png_sha256": sha256(artifact.png).hexdigest(), "audit": metrics})
            except Exception as exc:
                rows.append({"id": line_id, "status": "failed", "seed": line_seed,
                             "error_type": type(exc).__name__})
        audited = [r["audit"] for r in rows if r["status"] in ("measured", "unusable")]
        measured = [r["audit"] for r in rows if r["status"] == "measured"]
        results[candidate] = {"status": "complete" if len(measured) == len(LINES) else "incomplete",
                              "version": runner.version, "lines": rows,
                              "summary": {"measured": len(measured), "total": len(LINES),
                                          "content_findings": sum(m["content_findings"] for m in audited),
                                          "layout_findings": sum(m["layout_findings"] for m in audited),
                                          "blank": sum(m["blank"] for m in audited)}}
    from vanguard import handwriting
    renderer_digest = sha256(Path(handwriting.__file__).read_bytes()).hexdigest()
    return {"schema": SCHEMA, "seed": seed, "environment": _environment(),
            "renderer_sha256": renderer_digest,
            "fixture_sha256": sha256(json.dumps(LINES, ensure_ascii=False).encode()).hexdigest(),
            "fixture_ids": [line_id for line_id, _ in LINES], "candidates": results,
            "neural_executed": [name for name in NEURAL if results[name]["status"] != "unavailable"],
            "neural_measured": [name for name in NEURAL
                                if any(row["status"] == "measured" for row in results[name]["lines"])],
            "neural_quality_verified": []}
