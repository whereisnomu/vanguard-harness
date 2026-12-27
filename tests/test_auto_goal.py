import json
import subprocess
import sys

import pytest

from vanguard.auto_goal import configure_adapter
from vanguard.goals import GoalStore


@pytest.mark.parametrize("client", ["codex", "opencode", "pi"])
def test_adapter_lifecycle_is_local_and_preserves_other_configuration(tmp_path, client):
    repo = tmp_path / "project"
    repo.mkdir()
    store = tmp_path / "goals"
    preview = configure_adapter(client, str(repo), store, "preview")
    assert preview["would_change"] and not preview["changed"]
    path = repo / { "codex": ".codex/hooks.json", "opencode": ".opencode/plugins/vanguard-goal/index.ts",
                    "pi": ".pi/extensions/vanguard-goal.ts"}[client]
    assert not path.exists()
    if client == "codex":
        path.parent.mkdir()
        path.write_text('{"hooks":{"UserPromptSubmit":[{"hooks":[{"type":"command","command":"other"}]}]}}',
                        encoding="utf-8")
    installed = configure_adapter(client, str(repo), store, "install")
    assert installed["changed"] and path.is_file()
    assert not configure_adapter(client, str(repo), store, "install")["changed"]
    assert configure_adapter(client, str(repo), store, "status")["status"] == "client_trust_pending"
    assert configure_adapter(client, str(repo), store, "remove")["changed"]
    if client == "codex":
        assert json.loads(path.read_text(encoding="utf-8"))["hooks"]["UserPromptSubmit"] == [
            {"hooks": [{"type": "command", "command": "other"}]}]
    else:
        assert not path.exists()


def test_hook_stdio_uses_selected_store_and_does_not_expose_prompt(tmp_path):
    repo = tmp_path / "project"
    repo.mkdir()
    store = tmp_path / "goals"
    event = {"hook_event_name": "UserPromptSubmit", "cwd": str(repo),
             "session_id": "s", "turn_id": "t", "prompt": "Добавить экспорт"}
    result = subprocess.run([sys.executable, "-I", "-B", "-m", "vanguard.goal_hook",
                             "--client", "codex", "--repo", str(repo), "--store", str(store)],
                            input=json.dumps(event), text=True, capture_output=True, check=True)
    instruction = json.loads(result.stdout)["hookSpecificOutput"]["additionalContext"]
    assert "goal_id" in instruction and event["prompt"] not in instruction
    goals = list(store.glob("*.json"))
    assert len(goals) == 1
    assert GoalStore(store).get(goals[0].stem, repo)["objective"] == event["prompt"]


def test_modified_adapter_is_preserved(tmp_path):
    repo = tmp_path / "project"
    repo.mkdir()
    store = tmp_path / "goals"
    configure_adapter("pi", str(repo), store, "install")
    path = repo / ".pi/extensions/vanguard-goal.ts"
    path.write_text("custom", encoding="utf-8")
    result = configure_adapter("pi", str(repo), store, "remove")
    assert result["status"] == "unknown"
    assert path.read_text(encoding="utf-8") == "custom"
