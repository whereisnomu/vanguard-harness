import json

import pytest

from vanguard.agents import messages_for
from vanguard.process import python_executable


@pytest.mark.parametrize("backend", ["codex", "hermes"])
def test_external_worker_gets_resolved_check_command(tmp_path, backend, monkeypatch):
    monkeypatch.setenv("VANGUARD_PYTHON", "/example/python")
    task = {"id": "edit", "prompt": "Implement", "paths": ["src/"],
            "checks": [["{python}", "-m", "unittest"], ["git", "diff", "--check"]]}

    messages = messages_for(task, tmp_path, {"spec": "Full specification"}, backend=backend)
    content = messages[1]["content"]

    assert "Full specification" in content
    assert "src/" in content
    assert json.dumps([python_executable(), "-m", "unittest"]) in content
    assert "read_context" not in messages[0]["content"]
    assert "save_progress" not in messages[0]["content"]


def test_external_worker_without_python_checks_has_no_interpreter_hint(tmp_path):
    task = {"id": "edit", "prompt": "Implement", "paths": ["README.md"],
            "checks": [["git", "diff", "--check"]]}
    messages = messages_for(task, tmp_path, {"spec": "Update README"}, backend="codex")

    assert "Controller-resolved Python checks" not in messages[1]["content"]
