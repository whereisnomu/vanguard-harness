import pytest

from vanguard.goal_hook import handle_event
from vanguard.goals import GoalStore


def test_codex_prompt_creates_one_goal_per_turn_and_injects_only_id(tmp_path):
    repo = tmp_path / "project"
    repo.mkdir()
    store = GoalStore(tmp_path / "goals")
    event = {"hook_event_name": "UserPromptSubmit", "cwd": str(repo),
             "session_id": "session", "turn_id": "turn", "prompt": "Добавить экспорт"}
    first = handle_event(event, "codex", repo, store)
    second = handle_event(event, "codex", repo, store)
    assert first == second
    text = first["hookSpecificOutput"]["additionalContext"]
    assert "goal_id" in text
    assert "Добавить экспорт" not in text
    assert len(list(store.directory.glob("*.json"))) == 1
    handle_event({**event, "turn_id": "other"}, "codex", repo, store)
    assert len(list(store.directory.glob("*.json"))) == 2


def test_hook_ignores_other_projects_and_rejects_bad_events(tmp_path):
    repo = tmp_path / "project"
    repo.mkdir()
    store = GoalStore(tmp_path / "goals")
    event = {"hook_event_name": "UserPromptSubmit", "cwd": str(tmp_path), "prompt": "Task"}
    assert handle_event(event, "codex", repo, store) == {}
    with pytest.raises(ValueError):
        handle_event({**event, "cwd": str(repo), "prompt": ""}, "codex", repo, store)
    assert not store.directory.exists()
