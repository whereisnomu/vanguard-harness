from tools.smoke_xml_codex import create_fixture, fixture_plan
from vanguard.contracts import validate
from vanguard.knowledge import select_sections
from vanguard.process import git


def test_smoke_fixture_is_a_clean_git_project_with_scoped_requirements(tmp_path):
    repo = create_fixture(tmp_path)
    assert git(repo, "status", "--porcelain") == ""
    plan = validate(fixture_plan())
    ids = [task["id"] for task in plan["tasks"]]
    add = select_sections(plan["spec"], plan["spec_routing"], "add", ids)
    render = select_sections(plan["spec"], plan["spec_routing"], "render", ids)
    assert [section["id"] for section in add] == ["shared", "ADD"]
    assert [section["id"] for section in render] == ["shared", "ADD", "RENDER"]
