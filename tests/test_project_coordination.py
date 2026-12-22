import json
import subprocess

import pytest

from vanguard.coordination import CoordinationConflict, ProjectCoordinator
from vanguard.project_view import project_events, project_view, register_project_run


def git(directory, *args):
    return subprocess.run(["git", *args], cwd=directory, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def repo(tmp_path):
    directory = tmp_path / "repo"
    directory.mkdir()
    git(directory, "init", "-b", "main")
    git(directory, "-c", "user.name=Test", "-c", "user.email=test@localhost", "commit", "--allow-empty", "-m", "base")
    return directory


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


def make_run(repo, directory, run_id):
    directory.mkdir(parents=True)
    write_json(directory / "state.json", {
        "run_id": run_id, "repo": str(repo), "base": "a" * 40, "status": "complete",
        "tasks": {"api": {"status": "merged", "attempt": 1}},
    })
    write_json(directory / "plan.json", {"tasks": [
        {"id": "api", "title": "API", "paths": ["src/api.py"], "depends_on": []},
    ]})
    register_project_run(repo, run_id, directory)


def test_different_installations_share_leases(repo, tmp_path):
    first = ProjectCoordinator(tmp_path / "install-a", repo)
    second = ProjectCoordinator(tmp_path / "install-b", repo)
    lease = first.acquire("a", tmp_path / "a", ["src/"])
    try:
        with pytest.raises(CoordinationConflict):
            second.acquire("b", tmp_path / "b", ["src/api.py"])
        other = second.acquire("c", tmp_path / "c", ["docs/"])
        other.release()
    finally:
        lease.release()


def test_cards_and_cursor_are_project_scoped_and_do_not_expose_payload(repo, tmp_path):
    run = tmp_path / "install-a" / "runs" / "111111111111"
    make_run(repo, run, "111111111111")
    events = run / "events.jsonl"
    events.write_text(
        '{"at":"1","event":"task_started","task":"api","prompt":"secret"}\n'
        '{"at":"2","event":"task_failed","task":"api","error":"secret"}\n'
        '{"at":"3","event":"task_merged","task":"api","commit":"' + "b" * 40 + '"}\n'
        '{"at":"4","event":"task_started"', encoding="utf-8")
    view = project_view(repo)
    assert view["runs"][0]["tasks"][0]["paths"] == ["src/api.py"]
    page = project_events(repo, limit=2)
    assert [event["event"] for event in page["events"]] == ["task_started", "task_failed"]
    assert "secret" not in json.dumps(page)
    next_page = project_events(repo, cursor=page["cursor"], limit=2)
    assert [event["event"] for event in next_page["events"]] == ["task_merged"]
    with events.open("a", encoding="utf-8") as stream:
        stream.write('}\n')
    assert len(project_events(repo, cursor=next_page["cursor"])["events"]) == 1
    other = tmp_path / "other"
    other.mkdir()
    git(other, "init")
    assert project_view(other)["runs"] == []
    with pytest.raises(ValueError):
        project_events(other, cursor=page["cursor"])


def test_new_runs_are_discovered_after_reconnect(repo, tmp_path):
    first = tmp_path / "a"
    make_run(repo, first, "111111111111")
    (first / "events.jsonl").write_text('{"event":"run_finished","status":"complete"}\n', encoding="utf-8")
    page = project_events(repo)
    second = tmp_path / "b"
    make_run(repo, second, "222222222222")
    (second / "events.jsonl").write_text('{"event":"task_started","task":"api"}\n', encoding="utf-8")
    assert [e["run_id"] for e in project_events(repo, cursor=page["cursor"])["events"]] == ["222222222222"]

def test_mcp_clients_share_view_and_feed_across_installations(repo, tmp_path):
    from vanguard.mcp_server import VanguardMCPService

    run = tmp_path / "run"
    make_run(repo, run, "111111111111")
    (run / "events.jsonl").write_text('{"event":"task_started","task":"api"}\n', encoding="utf-8")
    first = VanguardMCPService(root=tmp_path / "install-a")
    second = VanguardMCPService(root=tmp_path / "install-b")
    assert first.project_view(str(repo))["runs"] == second.project_view(str(repo))["runs"]
    assert first.project_events(str(repo)) == second.project_events(str(repo))

def test_public_feed_exposes_safe_file_and_check_evidence(repo, tmp_path):
    run = tmp_path / "run"
    make_run(repo, run, "111111111111")
    (run / "events.jsonl").write_text(
        '{"event":"tool_completed","tool":"write_file","path":"src/api.py","error":false,"args":"secret"}\n'
        '{"event":"tool_completed","tool":"edit_file","path":"../private","error":true}\n'
        '{"event":"check_completed","phase":"integration","index":1,"code":2,"output":"secret"}\n'
        '{"event":"tool_completed","tool":"read_file","path":"private"}\n', encoding="utf-8")
    page = project_events(repo)
    assert len(page["events"]) == 3
    assert page["events"][0]["path"] == "src/api.py"
    assert "path" not in page["events"][1]
    assert page["events"][2]["code"] == 2
    assert "secret" not in json.dumps(page)
