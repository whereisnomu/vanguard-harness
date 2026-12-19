"""The Vanguard adapter and standalone distribution share the extraction core."""
from pathlib import Path

from vanguard.handwriting_onboarding import bank, layout
from vanguard import paths

ROOT = Path(__file__).resolve().parents[1]


def test_adapter_uses_studio_sources():
    core = ROOT / "packages" / "handwriting-studio" / "src" / "handwriting_studio" / "core"
    assert Path(bank.__file__).resolve() == (core / "bank.py").resolve()
    assert Path(layout.__file__).resolve() == (core / "layout.py").resolve()
    assert layout.validate_layout(layout.make_layout(set_name="basic"))["set"] == "basic"


def test_skill_copies_match():
    source = ROOT / "packages" / "handwriting-studio" / "skills" / "handwriting-studio" / "SKILL.md"
    bundled = ROOT / "src" / "vanguard" / "assets" / "skills" / "handwriting-studio" / "SKILL.md"
    assert source.read_bytes() == bundled.read_bytes()
    checkout = ROOT / ".agents" / "skills" / "handwriting-studio" / "SKILL.md"
    if checkout.exists():
        assert checkout.read_bytes() == source.read_bytes()
    assert "handwriting-studio" in paths.vanguard_skills()