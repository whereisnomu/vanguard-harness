from pathlib import Path

import pytest

from vanguard.capabilities import build_catalog
from vanguard.contracts import ContractError


def write_skill(root, directory, frontmatter, body=b""):
    skill = root / directory
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_bytes(b"---\n" + frontmatter + b"\n---\n" + body)


def test_catalog_is_sorted_and_uses_only_frontmatter(tmp_path):
    write_skill(tmp_path, "z-skill", b"name: z-skill\ndescription: >-\n  A folded\n  description.", b"\xff")
    write_skill(tmp_path, "a-skill", b'name: a-skill\ndescription: "A quoted description."')
    assert build_catalog(tmp_path)["skills"] == [
        {"name": "a-skill", "description": "A quoted description."},
        {"name": "z-skill", "description": "A folded description."},
    ]


@pytest.mark.parametrize("name", ["../outside", "other-skill"])
def test_catalog_rejects_names_that_do_not_identify_the_skill_directory(tmp_path, name):
    write_skill(tmp_path, "one-skill", f"name: {name}\ndescription: A skill.".encode())
    with pytest.raises(ContractError, match="one-skill"):
        build_catalog(tmp_path)


def test_catalog_rejects_duplicate_declared_names(tmp_path):
    write_skill(tmp_path, "a-skill", b"name: a-skill\ndescription: First skill.")
    write_skill(tmp_path, "z-skill", b"name: a-skill\ndescription: Duplicate skill.")
    with pytest.raises(ContractError, match="a-skill"):
        build_catalog(tmp_path)


@pytest.mark.parametrize("description", [b"- list item", b"{key: value}", b"x" * 8192])
def test_catalog_rejects_invalid_or_unbounded_description(tmp_path, description):
    write_skill(tmp_path, "one-skill", b"name: one-skill\ndescription: " + description)
    with pytest.raises(ContractError, match="one-skill"):
        build_catalog(tmp_path)


def test_catalog_rejects_linked_skill_file(tmp_path):
    skills = tmp_path / "skills"
    skill = skills / "linked"
    skill.mkdir(parents=True)
    target = tmp_path / "outside.md"
    target.write_bytes(b"---\nname: linked\ndescription: Outside root.\n---\n")
    try:
        (skill / "SKILL.md").symlink_to(target)
    except (NotImplementedError, OSError):
        pytest.skip("File symlinks are unavailable")
    with pytest.raises(ContractError, match="linked"):
        build_catalog(skills)


def test_installed_catalog_exposes_exact_worker_tool_gates():
    root = Path(__file__).resolve().parents[1] / ".agents" / "skills"
    catalog = build_catalog(root)
    assert {"tdd", "cli-anything", "modern-web-guidance"} <= {item["name"] for item in catalog["skills"]}
    tools = {item["name"]: item for item in catalog["tools"]}
    assert {name: (item["backends"], item["required_skills"]) for name, item in tools.items()
            if item["required_skills"]} == {
        "cli_anything_catalog": (["local"], ["cli-anything"]),
        "modern_web_guidance": (["local"], ["modern-web-guidance"]),
    }
    assert tools["read_file"]["required_skills"] == []
