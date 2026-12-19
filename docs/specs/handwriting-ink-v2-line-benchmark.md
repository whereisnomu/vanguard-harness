# Offline line benchmark

Run from the checkout root with the handwriting extra already installed:

```powershell
$env:PYTHONPATH = "src;."
python -m unittest discover -s tests -p test_ink_v2_line_benchmark.py
python -c "from handwriting_ink_v2.line_benchmark import run_benchmark; import json; print(json.dumps(run_benchmark(seed=19), ensure_ascii=False, indent=2))"
```

The benchmark uses three frozen synthetic Cyrillic lines (including symbols).
They are held out from any tuning in this example. Do not use them to select
parameters and then describe them as held out. For real evaluation lock a separate
corpus and protocol with `curation.py` before tuning.

## What runs

The legacy candidate calls the existing layout and PNG renderer with a tiny
synthetic bitmap glyph bank. The synthetic candidate uses the same layout with a
deterministically slanted glyph bank. Neither is a writer-specific handwriting
model. They exercise the comparison pipeline, not the quality of the user's
handwriting. No personal files or persistent output are read or written. PNGs
and audit overlays are created in a temporary directory and removed.

Each candidate receives the same line and derived seed. Reports contain fixture
and renderer fingerprints, package and Python versions, image hashes, measured
render time and separate optional adapter-reported loading time. Timing varies
with hardware and load. Package versions are installed distribution metadata.
Audit results separate structural metadata comparison from raster layout flags.
Matching metadata cannot verify visible text. The built-in run requests no OCR,
and supplies no word boxes, so word-height and word-gap checks are unavailable.
Manual reading remains necessary even with no flags. Blank images are marked
unusable and require review. The synthetic scores do not estimate neural quality.

`neural_executed` lists explicitly invoked candidates, including failed ones.
`neural_measured` lists candidates with at least one nonblank audited output.
Neither indicates verified quality. `neural_quality_verified` remains empty
because this benchmark does not perform human review or visual transcription.
Per-line status distinguishes measured, unusable and failed outputs.

## Explicit local runners

```python
from handwriting_ink_v2.line_benchmark import Artifact, LocalRunner, run_benchmark

# Implement this only after reviewing the local code, weights, licenses and
# offline behavior. The caller supplies the callable; nothing is auto-discovered.
def approved_render(text, seed):
    png_bytes = local_model_render(text, seed)
    return Artifact(png=png_bytes, rendered_text=None, load_seconds=None)

report = run_benchmark(seed=19, runners={
    "diffink": LocalRunner(version="reviewed-local-version", render=approved_render)
})
```

The callable receives text and a deterministic per-line integer seed. Return a
PNG byte string in an `Artifact`, optionally with structural rendered text and a
nonnegative loading duration. The benchmark does not install, download, invoke
shell commands, or inspect personal directories. The callable is trusted code;
its offline behavior and resource limits must be reviewed by its operator.
Failures record only exception types to avoid leaking local paths. A fixed seed
does not ensure identical output across devices or library versions.

DiffInk, Graves RNN and DiffusionPen are unavailable by default. A successful
local runner yields limited measurements and still requires quality review.
DiffInk and Graves RNN generate trajectories in their research descriptions;
DiffusionPen is an offline image comparator. See the cited shortlist in
`research/handwriting-rendering/line-generation-v2/`. Cyrillic and mathematical
accuracy require separate held-out evaluation and human review.
