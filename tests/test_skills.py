import json
from pathlib import Path

from vanguard import skills
from vanguard.cli import main


def _skill(root, name, description="Useful test skill.", extra=""):
    directory = root / name
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "SKILL.md").write_text(
        f"---\nname: {name}\ndescription: {description}\n---\n{extra}", encoding="utf-8")
    return directory


def test_parse_front_matter_handles_inline_folded_literal_and_quotes():
    inline = "---\nname: demo\ndescription: \"Simple: quoted\"\n---\nbody\n"
    assert skills.parse_front_matter(inline) == {"name": "demo", "description": "Simple: quoted"}

    folded = ("---\nname: demo\ndescription: >-\n  First line\n  second line.\nlicense: MIT\n---\n")
    assert skills.parse_front_matter(folded)["description"] == "First line second line."
    assert skills.parse_front_matter(folded)["license"] == "MIT"

    literal = "---\nname: demo\ndescription: |\n  Line one\n  Line two\n---\n"
    assert skills.parse_front_matter(literal)["description"] == "Line one\nLine two"

    nested = ("---\nname: demo\ndescription: 'Single'\ncredits:\n  skill: other\n---\n")
    meta = skills.parse_front_matter(nested)
    assert meta == {"name": "demo", "description": "Single", "credits": ""}
    assert skills.parse_front_matter("no front matter\n") is None
    assert skills.parse_front_matter("---\nname: demo\n") is None


def test_scan_reports_valid_and_invalid_skills(tmp_path):
    source = tmp_path / "skills"
    _skill(source, "good")
    bad_name = source / "bad-name"
    bad_name.mkdir()
    (bad_name / "SKILL.md").write_text("---\nname: other\ndescription: x\n---\n", encoding="utf-8")
    no_description = source / "no-description"
    no_description.mkdir()
    (no_description / "SKILL.md").write_text("---\nname: no-description\n---\n", encoding="utf-8")
    no_front = source / "no-front"
    no_front.mkdir()
    (no_front / "SKILL.md").write_text("plain text\n", encoding="utf-8")
    oversized = source / "oversized"
    oversized.mkdir()
    (oversized / "SKILL.md").write_text(
        "---\nname: oversized\ndescription: x\n---\n" + "a" * skills.MAX_SKILL_BYTES, encoding="utf-8")
    (source / "not-a-skill").mkdir()

    entries = {entry["name"]: entry for entry in skills.scan(source)}

    assert set(entries) == {"good", "bad-name", "no-description", "no-front", "oversized"}
    assert entries["good"]["valid"] and entries["good"]["description"] == "Useful test skill."
    assert any("does not match folder" in error for error in entries["bad-name"]["errors"])
    assert any("no description" in error for error in entries["no-description"]["errors"])
    assert any("front matter" in error for error in entries["no-front"]["errors"])
    assert any("20000-byte" in error for error in entries["oversized"]["errors"])


def test_catalog_reports_installation_state(tmp_path):
    source = tmp_path / "skills"
    home = tmp_path / "home"
    _skill(source, "good")
    skills.install(source, targets={"agents": home / ".agents" / "skills"})
    (home / ".codex" / "skills" / "good").mkdir(parents=True)
    (home / ".codex" / "skills" / "good" / "SKILL.md").write_text("old copy", encoding="utf-8")

    entry = skills.catalog(source, home)[0]

    assert entry["installed"] == {"agents": "same", "codex": "different"}


def test_install_copies_to_codex_folders_and_preserves_conflicts(tmp_path):
    source = tmp_path / "skills"
    _skill(source, "one")
    _skill(source, "two")
    targets = skills.client_dirs(tmp_path / "home")

    first = skills.install(source, ["one"], targets=targets)
    assert first["skills"]["one"] == {"agents": "installed", "codex": "installed"}
    assert (targets["agents"] / "one" / "SKILL.md").is_file()
    assert (targets["codex"] / "one" / "SKILL.md").is_file()

    second = skills.install(source, ["one"], targets=targets)
    assert second["skills"]["one"] == {"agents": "unchanged", "codex": "unchanged"}

    local = targets["codex"] / "one" / "SKILL.md"
    local.write_text("local edit", encoding="utf-8")
    conflict = skills.install(source, ["one"], targets=targets)
    assert conflict["skills"]["one"] == {"agents": "unchanged", "codex": "conflict"}
    assert local.read_text(encoding="utf-8") == "local edit"

    replaced = skills.install(source, ["one"], targets=targets, replace=True)
    assert replaced["skills"]["one"] == {"agents": "unchanged", "codex": "installed"}
    assert local.read_text(encoding="utf-8") == (source / "one" / "SKILL.md").read_text(encoding="utf-8")

    defaults = skills.install(source, targets={k: tmp_path / k for k in ("a", "b")})
    assert defaults["requested"] == ["one", "two"]
    assert defaults["summary"] == {"installed": 4}


def test_install_reports_missing_and_invalid_without_copying(tmp_path):
    source = tmp_path / "skills"
    _skill(source, "good")
    broken = source / "broken"
    broken.mkdir()
    (broken / "SKILL.md").write_text("---\nname: wrong\ndescription: x\n---\n", encoding="utf-8")
    targets = {"agents": tmp_path / "agents"}

    result = skills.install(source, ["good", "broken", "absent"], targets=targets)

    assert result["skills"]["good"] == {"agents": "installed"}
    assert result["skills"]["broken"] == {"agents": "invalid"}
    assert result["skills"]["absent"] == {"agents": "missing"}
    assert not (targets["agents"] / "broken").exists()


def test_cli_lists_validates_and_installs_skills(tmp_path, capsys):
    source = tmp_path / "skills"
    home = tmp_path / "home"
    _skill(source, "demo")

    assert main(["skills", "list", "--source", str(source), "--home", str(home)]) == 0
    listed = json.loads(capsys.readouterr().out)
    assert listed["count"] == 1
    assert listed["skills"][0]["installed"] == {"agents": "missing", "codex": "missing"}

    assert main(["skills", "validate", "--source", str(source)]) == 0
    assert json.loads(capsys.readouterr().out)["valid"] is True
    assert main(["skills", "validate", "absent", "--source", str(source)]) == 1
    assert json.loads(capsys.readouterr().out)["valid"] is False

    assert main(["skills", "install", "demo", "--source", str(source),
                 "--home", str(home), "--client", "codex"]) == 0
    installed = json.loads(capsys.readouterr().out)
    assert installed["skills"]["demo"] == {"codex": "installed"}
    assert (home / ".codex" / "skills" / "demo" / "SKILL.md").is_file()
    assert not (home / ".agents" / "skills" / "demo").exists()
    assert main(["skills", "install", "absent", "--source", str(source),
                 "--home", str(home)]) == 1


def test_doctor_reports_invalid_project_skills(tmp_path, monkeypatch):
    import vanguard.cli as cli

    source = tmp_path / "skills"
    _skill(source, "good")
    broken = source / "broken"
    broken.mkdir()
    (broken / "SKILL.md").write_text("no front matter\n", encoding="utf-8")
    info = {"config": {"source": "test", "path": None}, "state": None,
            "install_root": str(tmp_path),
            "skills": {"dir": str(source), "available": ["good", "broken"]}}

    class FakeClient:
        def models(self):
            return []

    monkeypatch.setattr(cli, "client_for", lambda *args: FakeClient())
    result = cli.doctor({"profiles": {"lmstudio": {"backend": "local"}}, "memory": {}},
                        tmp_path, info=info)

    validation = result["skills_validation"]
    assert validation["checked"] == 2
    assert validation["valid"] == 1
    assert [item["name"] for item in validation["invalid"]] == ["broken"]
    assert "SKILL.md must start with a --- front matter block" in validation["invalid"][0]["errors"]
    assert any("Invalid project skills: broken" in warning for warning in result["warnings"])


def test_project_skill_catalog_is_valid():
    root = Path(__file__).resolve().parents[1]
    source = root / ".agents" / "skills"
    if not source.is_dir():
        return
    report = skills.validation_report(source)
    assert report["valid"] is True, report["errors"]
    assert "vanguard-orchestrator" in report["skills"]
    assert "vg" in report["skills"]


def test_failed_replacement_preserves_existing_skill(tmp_path, monkeypatch):
    import pytest

    source = _skill(tmp_path / "source", "demo")
    target = tmp_path / "client" / "demo"
    target.mkdir(parents=True)
    (target / "SKILL.md").write_text("local edit", encoding="utf-8")
    real_replace = skills.os.replace

    def fail_install(src, dst):
        if Path(dst) == target and Path(src).name != "original":
            raise OSError("simulated installation failure")
        return real_replace(src, dst)

    monkeypatch.setattr(skills.os, "replace", fail_install)
    with pytest.raises(OSError, match="simulated installation failure"):
        skills.install(source.parent, ["demo"], targets={"agents": target.parent}, replace=True)
    assert (target / "SKILL.md").read_text(encoding="utf-8") == "local edit"
