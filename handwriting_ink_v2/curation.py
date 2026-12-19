"""Opt-in tools for a local handwriting corpus."""

from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import file_digest, sha256
import json
from pathlib import Path, PureWindowsPath
import re


_CHECKOUT = Path(__file__).resolve().parents[1]
_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
_PATH_PART = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]*")


@dataclass(frozen=True, repr=False)
class Sample:
    id: str
    writer_id: str
    session_id: str
    path: str
    expected: str
    content_sha256: str


@dataclass(frozen=True, repr=False)
class Corpus:
    samples: tuple[Sample, ...]
    fingerprint: str


def _checkout_ancestors(path: Path):
    for parent in (path, *path.parents):
        marker = parent / ".git"
        if marker.exists() or marker.is_symlink():
            yield parent


def _private_root(root: str | Path) -> Path:
    original = Path(root).absolute()
    try:
        resolved = original.resolve(strict=True)
        checkouts = (_CHECKOUT, *_checkout_ancestors(_CHECKOUT))
        for path in (original, resolved):
            if any(path.is_relative_to(repo) or repo.is_relative_to(path) for repo in checkouts):
                raise ValueError("private root must be separate from the checkout")
            if next(_checkout_ancestors(path), None) is not None:
                raise ValueError("private root must not be in a Git checkout")
        if resolved.anchor.startswith(("//", "\\\\")) or not resolved.is_dir():
            raise ValueError("private root must be an existing local directory")
    except (OSError, RuntimeError):
        raise ValueError("private root must be an accessible local directory") from None
    return resolved


def _private_file(root: Path, name: str) -> Path:
    parts = name.split("/") if isinstance(name, str) else []
    if not parts or any(not _PATH_PART.fullmatch(p) or p.endswith(".")
                        or PureWindowsPath(p).is_reserved() for p in parts):
        raise ValueError("expected a portable relative path under the private root")
    path = root.joinpath(*parts)
    try:
        resolved = path.resolve(strict=True)
        if resolved == root or not resolved.is_relative_to(root):
            raise ValueError("file resolves outside the private root")
        if any(next(_checkout_ancestors(candidate.parent), None) is not None
               for candidate in (path, resolved)):
            raise ValueError("private file must not be in a Git checkout")
        if not resolved.is_file() or resolved.stat().st_nlink != 1:
            raise ValueError("expected a regular private file without hard links")
    except (OSError, RuntimeError):
        raise ValueError("expected an accessible private file") from None
    return resolved


def _unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _fingerprint(value) -> str:
    return sha256(json.dumps(value, ensure_ascii=True, separators=(",", ":")).encode()).hexdigest()


def load_manifest(root: str | Path, manifest: str = "manifest.json") -> Corpus:
    """Load a versioned manifest and its sample fingerprints."""
    root = _private_root(root)
    path = _private_file(root, manifest)
    try:
        data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique_keys)
    except (OSError, UnicodeError, json.JSONDecodeError):
        raise ValueError("expected a readable UTF-8 JSON manifest") from None
    if not isinstance(data, dict) or type(data.get("version")) is not int or data["version"] != 1:
        raise ValueError("expected manifest version 1")
    rows = data.get("samples")
    if data.keys() != {"version", "samples"} or not isinstance(rows, list) or not rows:
        raise ValueError("manifest must contain a nonempty samples array and a version")

    samples = {}
    for row in rows:
        if not isinstance(row, dict) or row.keys() != {"id", "writer_id", "session_id", "path", "expected"}:
            raise ValueError("invalid sample fields")
        for field in ("id", "writer_id", "session_id"):
            if not isinstance(row[field], str) or not _ID.fullmatch(row[field]):
                raise ValueError(f"invalid opaque {field}")
        if row["id"] in samples:
            raise ValueError("duplicate sample ID")
        if not isinstance(row["expected"], str) or not row["expected"].strip():
            raise ValueError("expected result must be a nonblank string")
        sample_path = _private_file(root, row["path"])
        try:
            with sample_path.open("rb") as source:
                digest = file_digest(source, "sha256").hexdigest()
        except OSError:
            raise ValueError("could not read sample content") from None
        samples[row["id"]] = Sample(**row, content_sha256=digest)

    ordered = tuple(samples[key] for key in sorted(samples))
    fingerprint = _fingerprint([1, [(s.id, s.writer_id, s.session_id, s.path, s.expected,
                                    s.content_sha256) for s in ordered]])
    return Corpus(ordered, fingerprint)


def make_split(corpus: Corpus, *, seed: int, holdout_fraction: float = 0.2) -> dict:
    """Propose a seeded split over writer/session groups."""
    if type(seed) is not int:
        raise ValueError("seed must be an integer")
    if type(holdout_fraction) not in (int, float) or not 0 < holdout_fraction < 1:
        raise ValueError("holdout_fraction must be between zero and one (exclusive)")
    parents = {sample.id: sample.id for sample in corpus.samples}

    def representative(key: str) -> str:
        while parents[key] != key:
            parents[key] = parents[parents[key]]
            key = parents[key]
        return key

    first = {}
    for sample in corpus.samples:
        for key in (("writer", sample.writer_id), ("session", sample.session_id),
                    ("content", sample.content_sha256)):
            other = first.setdefault(key, sample.id)
            parents[representative(sample.id)] = representative(other)

    groups: dict[str, list[str]] = {}
    for sample_id in sorted(parents):
        groups.setdefault(representative(sample_id), []).append(sample_id)
    if len(groups) < 2:
        raise ValueError("split requires at least two independent writer/session groups")
    ranked = sorted(groups.values(), key=lambda ids: (_fingerprint([seed, ids]), ids))
    count = max(1, min(len(ranked) - 1, int(len(ranked) * holdout_fraction + 0.5)))
    split = {
        "version": 1,
        "corpus_fingerprint": corpus.fingerprint,
        "tuning_ids": sorted(id_ for group in ranked[count:] for id_ in group),
        "holdout_ids": sorted(id_ for group in ranked[:count] for id_ in group),
    }
    validate_split(corpus, split)
    return split


def validate_split(corpus: Corpus, split: dict) -> None:
    """Validate complete, leakage-free coverage of a corpus snapshot."""
    if (not isinstance(split, dict)
            or split.keys() != {"version", "corpus_fingerprint", "tuning_ids", "holdout_ids"}
            or type(split["version"]) is not int or split["version"] != 1):
        raise ValueError("expected a version 1 split")
    if split["corpus_fingerprint"] != corpus.fingerprint:
        raise ValueError("split fingerprint does not match the corpus")
    tuning, holdout = split["tuning_ids"], split["holdout_ids"]
    if any(not isinstance(ids, list) or not ids or not all(isinstance(s, str) for s in ids)
           for ids in (tuning, holdout)):
        raise ValueError("both splits must be nonempty lists of sample IDs")
    assigned = set(tuning + holdout)
    if len(assigned) != len(tuning) + len(holdout) or assigned != {s.id for s in corpus.samples}:
        raise ValueError("split must assign every corpus sample exactly once")

    held = set(holdout)
    tuning_samples = [s for s in corpus.samples if s.id not in held]
    holdout_samples = [s for s in corpus.samples if s.id in held]
    if ({s.writer_id for s in tuning_samples} & {s.writer_id for s in holdout_samples}
            or {s.session_id for s in tuning_samples} & {s.session_id for s in holdout_samples}):
        raise ValueError("writer or session crosses splits")
    if {s.content_sha256 for s in tuning_samples} & {s.content_sha256 for s in holdout_samples}:
        raise ValueError("duplicate sample content crosses splits")


def score_holdout(corpus: Corpus, split: dict, predictions: Mapping[str, str]) -> dict:
    """Score exact matches on the held-out samples only."""
    validate_split(corpus, split)
    if not isinstance(predictions, Mapping) or any(
        not isinstance(key, str) or not _ID.fullmatch(key) or not isinstance(value, str)
        for key, value in predictions.items()
    ):
        raise ValueError("predictions must map opaque sample IDs to strings")

    held = set(split["holdout_ids"])
    observed = set(predictions)
    compared = held & observed
    missing = held - observed
    unexpected = observed - held
    mismatched = [s.id for s in corpus.samples if s.id in compared and predictions[s.id] != s.expected]
    matches = len(compared) - len(mismatched)
    return {
        "version": 1,
        "status": "incomplete" if missing or unexpected else "complete",
        "holdout_count": len(held),
        "prediction_count": len(observed),
        "compared_count": len(compared),
        "exact_match_count": matches,
        "exact_match_rate": matches / len(held),
        "missing_ids": sorted(missing),
        "unexpected_ids": sorted(unexpected),
        "mismatched_ids": sorted(mismatched),
    }
