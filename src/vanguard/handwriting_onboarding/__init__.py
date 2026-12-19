"""Compatibility adapter to the shared Handwriting Studio core."""
from pathlib import Path

_here = Path(__file__).resolve().parent
_bundled = _here.parent / "_handwriting_core"
_checkout = _here.parents[2] / "packages" / "handwriting-studio" / "src" / "handwriting_studio" / "core"
_core = _bundled if _bundled.is_dir() else _checkout
if not _core.is_dir():
    raise ImportError("Handwriting Studio core is missing from this Vanguard installation")
__path__ = [str(_core)]
