import pytest

from test_controller_outcomes import _plan, _repo, _worker
from vanguard.app_runtime import AppRuntime
from vanguard.runner import Orchestrator


def browser_run(tmp_path, worker, **options):
    plan = _plan(["{python}", "-c", "print('unit ok')"])
    plan["tasks"][0]["requires"].append("local_browser")
    return Orchestrator(
        _repo(tmp_path / "repo"), plan, tmp_path / "run", worker=worker,
        worker_routes={"implementer": {"backend": "codex", "local_browser": True}},
        **options,
    )


@pytest.mark.parametrize("stale", [False, True])
def test_green_command_cannot_replace_live_browser(tmp_path, stale):
    def worker(task, directory, context):
        if not stale:
            return _worker(task, directory, context)
        AppRuntime.record_ui_evidence(
            runner.root, runner.state["run_id"], task_id="verify", attempt=1,
            criterion_id="result-created", verdict="pass", expected="result.txt contains accepted",
            observed="accepted", artifacts=[("old.json", "application/json", b"{}")],
            revision={"head": "a"*40, "files_sha256": "b"*64, "index_sha256": "c"*64},
        )
        return _worker(task, directory, context)

    runner = browser_run(tmp_path, worker)
    result = runner.execute()
    assert result["status"] != "complete"


@pytest.mark.parametrize("change", [
    {"attempt": 2}, {"criterion_id": "other"}, {"revision": {}},
    {"observed": "light"}, {"observed": ""}, {"verdict": "blocked"},
])
def test_probe_must_match_controller_binding_and_result(tmp_path, change):
    binding = dict(task_id="verify", attempt=1, criterion_id="theme", expected="dark",
                   revision={"head": "a"*40, "files_sha256": "b"*64, "index_sha256": "c"*64})

    def probe(directory, **request):
        return {**request, "observed": "dark", "verdict": "pass", **change}

    entry = AppRuntime.verify_browser(tmp_path, "run", tmp_path, probe, binding=binding,
                                      command_ok=True, worker_verdict="pass")
    assert entry["verdict"] != "pass"


def test_contradiction_and_sensitive_diagnostics(tmp_path):
    binding = dict(task_id="verify", attempt=1, criterion_id="theme", expected="dark",
                   revision={"head": "a"*40, "files_sha256": "b"*64, "index_sha256": "c"*64})
    for value in ("dark", "light token=fixture123456"):

        def probe(directory, **request):
            return dict(request, observed=value, verdict="pass")

        entry = AppRuntime.verify_browser(tmp_path, "run", tmp_path, probe, binding=binding,
                                          command_ok=True, worker_verdict="fail")
        assert entry["verdict"] == "fail"
    for path in tmp_path.rglob("*.json"):
        assert "fixture123456" not in path.read_text(encoding="utf-8")


def test_merge_must_repeat_browser_check(tmp_path):
    observations = []

    def observe(directory, **binding):
        observations.append(directory)
        value = binding["expected"] if len(observations) == 1 else "regressed"
        return dict(binding, observed=value, verdict="pass")

    runner = browser_run(tmp_path, _worker, browser_observer=observe)
    result = runner.execute()
    assert result["status"] != "complete"
    assert len(set(observations)) == 2
