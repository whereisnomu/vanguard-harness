import pytest
from test_runner import contract, task
from test_runner import repo as repo

from vanguard.contracts import validate
from vanguard.runner import Orchestrator

FULL = ["{python}", "-m", "pytest", "-q"]
LINT = ["{python}", "-m", "ruff", "check", "src", "tests", "tools"]


def plan():
    item = task("one", paths=["tests/"], checks=[FULL, ["echo", "required"]])
    item["selectable_checks"] = [0]
    return dict(contract([item]), integration_checks=[FULL, LINT], test_dependencies={})


@pytest.mark.parametrize("missing", [FULL, LINT])
def test_selectable_requires_approved_full_final(missing):
    data = plan()
    data["integration_checks"].remove(missing)
    with pytest.raises(ValueError, match="final"):
        validate(data)


def test_added_test_is_selected_and_final_is_full(repo, tmp_path):
    calls = []

    class Fixture(Orchestrator):
        def run_check_command(self, argv, directory, timeout):
            calls.append(argv)
            return dict(code=0, output="", seconds=0.01, timeout=False)

    def edit(task, directory, context):
        (directory / "tests").mkdir()
        (directory / "tests/test_new.py").write_text("def test_new(): pass\n")
        return {"summary": "added test"}

    result = Fixture(repo, plan(), tmp_path / "run", edit).execute()
    assert result["status"] == "complete", result
    assert calls == [FULL + ["tests/test_new.py"], ["echo", "required"]] * 2 + [FULL, LINT]


def test_dependency_union_and_unknown_changes_fall_back(tmp_path):
    from vanguard.test_selection import select_tests

    source = "src/example/feature.py"
    targets = ["tests/test_cli.py", "tests/test_feature.py"]
    deps = {source: targets}
    for path in [source, *targets, "tests/conftest.py", "pyproject.toml", "src/example/shared.py"]:
        file = tmp_path / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text("")
    assert select_tests(tmp_path, [source, targets[0]], deps)[0] == targets
    for changes in ([], [source, "tests/conftest.py"], ["pyproject.toml"], ["src/example/shared.py"],
                    ["tests/test_old.py", targets[0]], ["tests/test_deleted.py"]):
        assert select_tests(tmp_path, changes, deps)[0] == []
    (tmp_path / targets[1]).unlink()
    assert select_tests(tmp_path, [source], deps)[0] == []
