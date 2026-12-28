import json
import sys

import pytest

from vanguard.configured_runtime import ConfiguredRuntime
from vanguard.action_recovery import ActionRecoveryStore, application_action_blocker
from vanguard.user_presence import WindowsPresence
from vanguard.runner import Orchestrator
from vanguard.reconciliation import reconcile
from test_controller_outcomes import _plan, _repo, _worker


def test_default_windows_presence_fails_closed_when_idle_is_unknown(monkeypatch):
    monkeypatch.setattr("vanguard.user_presence.windows_idle_seconds", lambda: None)
    signals = WindowsPresence()()
    assert signals.idle_seconds is None
    assert signals.video is signals.game is signals.call is None


def test_browser_probe_measures_without_receiving_expected_value(tmp_path):
    script = tmp_path / "probe.py"
    script.write_text(
        "import json,sys\nr=json.load(sys.stdin)\n"
        "assert 'expected' not in r\nr['observed']='dark'\nprint(json.dumps(r))\n",
        encoding="utf-8",
    )
    runtime = ConfiguredRuntime({"browser": {"argv": [sys.executable, str(script)]}})
    binding = dict(task_id="verify", attempt=1, criterion_id="theme", expected="dark",
                   revision={"head": "a"*40, "files_sha256": "b"*64, "index_sha256": "c"*64})
    result = runtime.observe_browser(tmp_path, **binding)
    assert result == {**binding, "observed": "dark", "verdict": "pass"}


def test_invalid_or_unbound_probe_never_passes(tmp_path):
    runtime = ConfiguredRuntime({"browser": {"argv": [sys.executable, "-c", "print('{}')"]}})
    assert runtime.observe_browser(tmp_path, task_id="verify", expected="dark") is None
    with pytest.raises(ValueError):
        ConfiguredRuntime({"browser": {"argv": ["python", "-c", "print(1)"]}})


def test_registered_actions_are_task_scoped_and_not_repeated(tmp_path):
    output = tmp_path / "count"
    config = {"project": str(tmp_path), "actions": {"save": {"kind": "command", "argv": [
        sys.executable, "-c", "from pathlib import Path;p=Path('count');p.write_text(p.read_text()+'x' if p.exists() else 'x')"
    ]}}, "tasks": {"verify": ["save"]}}
    runtime = ConfiguredRuntime(config, project=tmp_path)
    revision = {"head": "a"*40, "files_sha256": "b"*64, "index_sha256": "c"*64}
    runtime.run_actions(tmp_path, tmp_path / "journal", "verify", revision)
    runtime.run_actions(tmp_path, tmp_path / "journal", "verify", revision)
    assert output.read_text() == "x"
    with pytest.raises(ValueError):
        ConfiguredRuntime({"actions": {}, "tasks": {"verify": ["missing"]}})
    with pytest.raises(ValueError, match="project"):
        ConfiguredRuntime(config, project=tmp_path / "other")


def test_action_failure_requires_reconciliation_before_retry(tmp_path):
    runtime = ConfiguredRuntime({"project": str(tmp_path), "actions": {"save": {"kind": "command", "argv": [
        sys.executable, "-c", "raise SystemExit(1)"
    ]}}, "tasks": {"verify": ["save"]}}, project=tmp_path)
    revision = {"head": "a"*40, "files_sha256": "b"*64, "index_sha256": "c"*64}
    for _ in range(2):
        with pytest.raises(RuntimeError):
            runtime.run_actions(tmp_path, tmp_path / "journal", "verify", revision)
    assert any(json.loads(p.read_text())["pending"] for p in (tmp_path / "journal").glob("*.json"))


def test_controller_uses_configured_probe_and_task_grant(tmp_path):
    probe = tmp_path / "probe.py"
    probe.write_text(
        "import json,sys,pathlib\nr=json.load(sys.stdin)\n"
        "r['observed']=pathlib.Path('result.txt').read_text() + ' created'\nprint(json.dumps(r))\n",
        encoding="utf-8",
    )
    marker = tmp_path / "action-count"
    action = [sys.executable, "-c", f"from pathlib import Path; Path({str(marker)!r}).write_text('done')"]
    repo = _repo(tmp_path / "repo")
    adapters = ConfiguredRuntime({"project": str(repo), "browser": {"argv": [sys.executable, str(probe)]},
                                  "actions": {"save": {"kind": "command", "argv": action}},
                                  "tasks": {"verify": ["save"]}}, project=repo)
    plan = _plan(["{python}", "-c", "print('ok')"])
    plan["tasks"][0]["requires"].append("local_browser")
    plan["tasks"][0]["outcomes"][0]["criterion"] = "accepted created"
    runner = Orchestrator(repo, plan, tmp_path / "run", worker=_worker,
                          worker_routes={"implementer": {"backend": "codex", "local_browser": True}},
                          configured_runtime=adapters, browser_observer=adapters.observe_browser)
    assert runner.execute()["status"] == "complete"
    assert marker.read_text() == "done"
    assert list((tmp_path / "run" / "application-actions").glob("*.json"))


def test_application_dispatch_is_audited_and_resume_binds_configuration(tmp_path, monkeypatch):
    monkeypatch.setenv("VANGUARD_CONTROL_PLANE", "1")
    repo = _repo(tmp_path / "repo")
    config = {"project": str(repo), "actions": {"save": {"kind": "command", "argv": [sys.executable, "-c", "print('ok')"]}},
              "tasks": {"verify": ["save"]}}
    adapters = ConfiguredRuntime(config, project=repo)
    plan = _plan(["{python}", "-c", "print('ok')"])
    root = tmp_path / "run"
    routes = {"implementer": {"backend": "local"}}
    runner = Orchestrator(repo, plan, root, worker=_worker, runtime={}, worker_routes=routes,
                          configured_runtime=adapters)
    assert runner.execute()["status"] == "complete"
    rows = [json.loads(line) for line in (root / "dispatch.jsonl").read_text().splitlines()]
    assert any(row.get("operation") == "controller_action" and row.get("tool") == "controller.application"
               for row in rows)
    assert reconcile(root)["findings"] == []
    changed = ConfiguredRuntime({**config, "tasks": {}}, project=repo)
    resumed = Orchestrator(repo, plan, root, worker=_worker, runtime={}, worker_routes=routes,
                           configured_runtime=changed, resume=True)
    with pytest.raises(ValueError, match="original runtime adapter settings"):
        resumed.execute()


def test_configured_auxiliary_qualifies_and_stays_project_scoped(tmp_path):
    script = tmp_path / "route.py"
    script.write_text(
        "import json,sys\nr=json.load(sys.stdin)\n"
        "v='check' if r['kind']=='classify' else [x['id'] for x in r['rows']]\n"
        "print(json.dumps({'value':v}))\n", encoding="utf-8",
    )
    route = {"argv": [sys.executable, str(script)], "version": "1", "boundary": "local"}
    cases = [{"id": "a", "kind": "classify", "input": "failure", "expected": "check"},
             {"id": "b", "kind": "search", "input": "query", "rows": [{"id": "x"}],
              "expected": ["x"]}]
    runtime = ConfiguredRuntime({"auxiliary": {
        "baseline": {**route, "name": "base"}, "candidate": {**route, "name": "candidate"},
        "cases": cases, "measurement_reference": "local experiment",
        "measurements": {"baseline": {"seconds": 2, "cost": 1},
                         "candidate": {"seconds": 1, "cost": 1}},
    }}, project="project")
    assert runtime.router.report["enabled"]
    assert runtime.router.classify("project", "failure", "unknown") == "check"
    assert runtime.router.classify("other", "failure", "unknown") == "unknown"
    script.write_text("print('{}')", encoding="utf-8")
    assert runtime.router.classify("project", "failure", "unknown") == "unknown"


def test_route_prefers_background_and_browser_requires_readback(tmp_path):
    browser = tmp_path / "browser.py"
    browser.write_text(
        "import json,sys\nr=json.load(sys.stdin)\nr['status']='invoked'\nprint(json.dumps(r))\n",
        encoding="utf-8",
    )
    readback = tmp_path / "readback.py"
    readback.write_text(
        "import json,sys\nr=json.load(sys.stdin)\nr.update(status='applied', result={'opened': True})\n"
        "print(json.dumps(r))\n", encoding="utf-8",
    )
    config = {"project": str(tmp_path), "actions": {
        "web": {"kind": "browser", "origin": "http://127.0.0.1:8000", "argv": [sys.executable, str(browser)],
                "readback_argv": [sys.executable, str(readback)]},
        "cli": {"kind": "command", "argv": [sys.executable, "-c", "open('background','w').close()"]},
        "preferred": {"kind": "route", "background": "cli", "browser": "web"},
    }, "tasks": {"verify": ["preferred"], "open": ["web"]}}
    runtime = ConfiguredRuntime(config, project=tmp_path)
    revision = {"head": "a"*40, "files_sha256": "b"*64, "index_sha256": "c"*64}
    runtime.run_actions(tmp_path, tmp_path / "journal", "verify", revision)
    assert (tmp_path / "background").exists()
    runtime.run_actions(tmp_path, tmp_path / "journal", "open", revision)
    histories = [json.loads(p.read_text())["history"] for p in (tmp_path / "journal").glob("*.json")]
    assert {history[-1]["status"] for history in histories} == {"confirmed", "applied"}
    del config["actions"]["web"]["readback_argv"]
    with pytest.raises(ValueError, match="read-back"):
        ConfiguredRuntime(config, project=tmp_path)


def test_desktop_invocation_alone_cannot_confirm_save(tmp_path, monkeypatch):
    monkeypatch.setattr("vanguard.windows_automation.WindowsAutomation.invoke",
                        lambda *args: {"status": "invoked"})
    readback = tmp_path / "readback.py"
    readback.write_text(
        "import json,sys\nr=json.load(sys.stdin)\nr.update(status='unknown')\nprint(json.dumps(r))\n",
        encoding="utf-8",
    )
    config = {"project": str(tmp_path), "actions": {"save": {
        "kind": "desktop", "target": {"hwnd": 123, "pid": 456, "created": "123456"}, "control": "save",
        "readback_argv": [sys.executable, str(readback)],
    }}, "tasks": {"verify": ["save"]}}
    runtime = ConfiguredRuntime(config, project=tmp_path)
    revision = {"head": "a"*40, "files_sha256": "b"*64, "index_sha256": "c"*64}
    with pytest.raises(RuntimeError, match="confirmed result"):
        runtime.run_actions(tmp_path, tmp_path / "journal", "verify", revision)
    assert application_action_blocker(tmp_path / "journal")


def test_successful_command_with_readback_cannot_confirm_missing_effect(tmp_path):
    probe = tmp_path / "readback.py"
    probe.write_text(
        "import json,sys\nr=json.load(sys.stdin)\nr.update(status='unknown')\nprint(json.dumps(r))\n",
        encoding="utf-8",
    )
    runtime = ConfiguredRuntime({"project": str(tmp_path), "actions": {"save": {
        "kind": "command", "argv": [sys.executable, "-c", "print('ok')"],
        "readback_argv": [sys.executable, str(probe)],
    }}, "tasks": {"verify": ["save"]}}, project=tmp_path)
    revision = {"head": "a"*40, "files_sha256": "b"*64, "index_sha256": "c"*64}
    with pytest.raises(RuntimeError, match="confirmed result"):
        runtime.run_actions(tmp_path, tmp_path / "journal", "verify", revision)
    assert application_action_blocker(tmp_path / "journal")


@pytest.mark.parametrize("status", ["applied", "not_applied", "unknown"])
def test_interrupted_action_requires_bound_readback(tmp_path, status):
    probe = tmp_path / "readback.py"
    observed = ("('applied' if __import__('pathlib').Path('executed').exists() else 'not_applied')"
                if status == "not_applied" else repr(status))
    probe.write_text(
        "import json,sys\nr=json.load(sys.stdin)\n"
        f"r.update(status={observed}, result={{'verified': True}})\nprint(json.dumps(r))\n",
        encoding="utf-8",
    )
    marker = tmp_path / "executed"
    runtime = ConfiguredRuntime({"project": str(tmp_path), "actions": {"save": {
        "kind": "command", "argv": [sys.executable, "-c", f"open({str(marker)!r},'w').close()"],
        "readback_argv": [sys.executable, str(probe)],
    }}, "tasks": {"verify": ["save"]}}, project=tmp_path)
    rev = {"head": "a"*40, "files_sha256": "b"*64, "index_sha256": "c"*64}
    journal = tmp_path / "journal"
    ActionRecoveryStore(journal, "verify:save").begin(
        phase="application", revision=rev, intent={"name": "save"}, budget={}, completed=[])
    assert application_action_blocker(journal)
    if status == "unknown":
        with pytest.raises(RuntimeError):
            runtime.run_actions(tmp_path, journal, "verify", rev)
        assert not marker.exists() and application_action_blocker(journal)
    else:
        runtime.run_actions(tmp_path, journal, "verify", rev)
        assert marker.exists() == (status == "not_applied")
        assert application_action_blocker(journal) is None
