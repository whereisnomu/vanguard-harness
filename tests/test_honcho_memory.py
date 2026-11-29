import json
import sqlite3
from hashlib import sha256
from io import BytesIO
from types import SimpleNamespace
from urllib.error import URLError

import pytest

from vanguard.cli import main
from vanguard.memory import Memory
from vanguard.process import git


def reference(project, key, content, evidence):
    def digest(*parts):
        return sha256(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()

    return {"fact_id": digest("fact", project, key),
            "evidence_id": digest("evidence", project, key, content, evidence)}


def test_semantic_recall_joins_project_ledger_and_caches_verified_references(tmp_path, monkeypatch, capsys):
    config = tmp_path / "harness.toml"
    config.write_text(
        '[memory]\nbackend = "honcho"\nhoncho_base_url = "https://example.invalid"\n'
        'honcho_workspace = "memory-test"\nhoncho_key_env = "VANGUARD_TEST_KEY"\n', encoding="utf-8"
    )
    monkeypatch.setenv("VANGUARD_TEST_KEY", "synthetic")
    project = str(tmp_path.resolve())
    ledger = Memory(tmp_path / ".vanguard/memory.sqlite3")
    ledger.put("a", project, "Checkpoint restored", "local/restore.json")
    ledger.put("b", "other-project", "Unrelated fact", "local/other.json")
    calls = []

    def respond(request, *, timeout):
        calls.append(request)
        if len(calls) > 1:
            raise URLError("synthetic outage")
        return BytesIO(json.dumps([
            {"metadata": reference("other-project", "b", "Unrelated fact", "local/other.json")},
            {"metadata": reference(project, "a", "Checkpoint restored", "local/restore.json"),
             "content": "remote wording"},
        ]).encode())

    monkeypatch.setattr("urllib.request.urlopen", respond)
    args = ["--config", str(config), "memory", "--repo", project, "--query", "recover interrupted execution"]

    assert main(args) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["source"] == "honcho"
    assert [fact["content"] for fact in result["facts"]] == ["Checkpoint restored"]
    assert result["facts"][0]["evidence"] == "local/restore.json"

    assert main(args) == 0
    cached = json.loads(capsys.readouterr().out)
    assert (cached["status"], cached["source"], cached["facts"]) == ("degraded", "cache", result["facts"])
    assert main(["--config", str(config), "memory", "status", "--repo", project]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "degraded"
    ledger.put("a", project, "Updated checkpoint", "local/updated.json")
    assert main(args) == 0
    assert json.loads(capsys.readouterr().out)["facts"] == []
    assert len(calls) == 3


def test_cli_reports_degraded_and_recalls_local_evidence(tmp_path, capsys):
    config = tmp_path / "harness.toml"
    config.write_text('[memory]\nbackend = "honcho"\n', encoding="utf-8")
    project = str(tmp_path.resolve())
    Memory(tmp_path / ".vanguard/memory.sqlite3").put(
        "test", project, "Verified behavior", "local/evidence.json"
    )

    assert main(["--config", str(config), "memory", "--repo", project, "--query", "behavior"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert isinstance(result, dict), "Honcho mode must expose the effective backend and degradation"
    assert result["status"] == "degraded"
    assert result["source"] == "sqlite"
    assert result["facts"][0]["evidence"] == "local/evidence.json"


def test_sqlite_keeps_legacy_facts_when_another_project_reuses_the_key(tmp_path):
    db_path = tmp_path / "memory.sqlite3"
    with sqlite3.connect(db_path) as db:
        db.execute("CREATE TABLE facts (id TEXT PRIMARY KEY, project TEXT, kind TEXT, "
                   "content TEXT, evidence TEXT, created TEXT)")
        db.execute("INSERT INTO facts VALUES ('shared', 'one', 'verified-result', "
                   "'original', 'one.json', '2025-01-01')")

    ledger = Memory(db_path)
    ledger.put("shared", "two", "new", "two.json")
    assert [fact["content"] for fact in ledger.search("one")] == ["original"]
    assert [fact["content"] for fact in ledger.search("two")] == ["new"]


def test_approved_fact_and_delivery_are_one_transaction(tmp_path, capsys):
    args, project = delivery_config(tmp_path)
    path = tmp_path / ".vanguard/memory.sqlite3"
    settings = {
        "backend": "honcho", "honcho_base_url": "https://example.invalid",
        "honcho_workspace": "memory-test", "honcho_key_env": "VANGUARD_TEST_KEY",
    }
    ledger = Memory(path, settings)
    ledger.put("kept", project, "Local only", "local/kept.json")
    ledger.put("approved", project, "Local verified fact", "local/approved.json",
               export_content="Explicitly reviewed snippet")
    assert main([*args, "flush", "--repo", project, "--dry-run"]) == 0
    assert [entry["action"] for entry in json.loads(capsys.readouterr().out)["actions"]] == ["send"]

    with sqlite3.connect(path) as db:
        db.execute("CREATE TRIGGER reject_delivery BEFORE INSERT ON memory_outbox BEGIN "
                   "SELECT raise(ABORT, 'synthetic queue failure'); END")
    with pytest.raises(sqlite3.IntegrityError, match="synthetic queue failure"):
        ledger.put("rolled-back", project, "Fact with an unsaved delivery", "local/failed.json",
                   export_content="Approved, but queue failed")
    assert {fact["id"] for fact in ledger.search(project)} == {"kept", "approved"}


def invoke(args):
    try:
        return main(args)
    except SystemExit as exc:
        return exc.code


def delivery_config(tmp_path):
    config = tmp_path / "harness.toml"
    config.write_text(
        '[memory]\nbackend = "honcho"\nhoncho_base_url = "https://example.invalid"\n'
        'honcho_workspace = "memory-test"\nhoncho_key_env = "VANGUARD_TEST_KEY"\n'
        'honcho_redact = ["internal-marker"]\n', encoding="utf-8"
    )
    return ["--config", str(config), "memory"], str(tmp_path.resolve())


def test_dry_run_is_offline_and_leaves_legacy_database_unchanged(tmp_path, monkeypatch, capsys):
    args, project = delivery_config(tmp_path)
    path = tmp_path / ".vanguard/memory.sqlite3"
    monkeypatch.setenv("VANGUARD_TEST_KEY", "synthetic")
    network_calls = []

    def unexpected(*args, **kwargs):
        network_calls.append(True)
        raise AssertionError("Dry-run invoked the network")

    monkeypatch.setattr("urllib.request.urlopen", unexpected)
    monkeypatch.setattr("honcho.Honcho", unexpected)
    assert invoke([*args, "flush", "--repo", project, "--dry-run"]) == 0
    assert json.loads(capsys.readouterr().out)["actions"] == []
    assert not path.parent.exists()

    Memory(path).put("one", project, "private ledger wording", "local/one.json")
    selection = tmp_path / "selection.json"
    selection.write_text(json.dumps([
        {"project": project, "id": "one", "export_content": "Verified internal-marker"}
    ]), encoding="utf-8")
    snapshot = path.read_bytes()
    migrate = [*args, "migrate", "--repo", project, "--from-export", str(selection)]
    assert invoke([*migrate, "--dry-run"]) == 0
    assert [item["action"] for item in json.loads(capsys.readouterr().out)["actions"]] == ["queue"]
    assert path.read_bytes() == snapshot
    assert invoke(migrate) == 0
    capsys.readouterr()
    snapshot = path.read_bytes()
    assert invoke([*args, "flush", "--repo", project, "--dry-run"]) == 0
    assert [item["action"] for item in json.loads(capsys.readouterr().out)["actions"]] == ["send"]
    assert path.read_bytes() == snapshot
    assert invoke([*args, "flush", "--repo", str(tmp_path / "other-project"), "--dry-run"]) == 0
    assert json.loads(capsys.readouterr().out)["actions"] == []
    assert network_calls == []


def test_delivery_reconciles_uncertain_after_restart_without_reposting(tmp_path, monkeypatch, capsys):
    args, project = delivery_config(tmp_path)
    monkeypatch.setenv("VANGUARD_TEST_KEY", "synthetic")
    ledger = Memory(tmp_path / ".vanguard/memory.sqlite3")
    ledger.put("one", project, "private ledger wording", "local/one.json")
    selection = tmp_path / "selection.json"
    selection.write_text(json.dumps([
        {"project": project, "id": "one", "export_content": "Verified INTERNAL-MARKER"},
    ]), encoding="utf-8")
    posted = []
    confirmation_visible = False

    class Client:
        def __init__(self, **kwargs):
            assert kwargs["max_retries"] == 0

        def peer(self, name):
            return self

        def session(self, name):
            return self

        def message(self, content, *, metadata):
            return {"content": content, "metadata": metadata}

        def add_messages(self, messages):
            posted.extend(messages)
            raise TimeoutError("accepted with no response")

    def respond(request, *, timeout):
        assert "/messages/list" in request.full_url
        return BytesIO(json.dumps({"items": posted if confirmation_visible else [], "pages": 1}).encode())

    monkeypatch.setattr("honcho.Honcho", Client)
    monkeypatch.setattr("urllib.request.urlopen", respond)

    def run(action, *options):
        assert invoke([*args, action, "--repo", project, *options]) == 0
        return json.loads(capsys.readouterr().out)

    run("migrate", "--from-export", str(selection))
    assert run("flush")["actions"][0]["state"] == "uncertain"
    assert run("status")["delivery"]["uncertain"] == 1
    assert run("flush")["actions"] == []
    assert run("retry")["actions"][0]["state"] == "uncertain"
    assert len(posted) == 1
    assert posted[0]["content"] == "Verified [redacted]"
    assert set(posted[0]["metadata"]) == {"fact_id", "evidence_id", "delivery_id"}
    assert "local/one.json" not in json.dumps(posted)
    confirmation_visible = True
    assert run("retry")["actions"][0]["state"] == "sent"
    assert run("status")["delivery"]["sent"] == 1
    assert run("migrate", "--from-export", str(selection))["actions"][0]["action"] == "skip"
    assert run("retry")["actions"] == run("flush")["actions"] == []
    assert len(posted) == 1


def test_retry_delivers_unsent_item_and_redacts_its_local_evidence_pointer(tmp_path, monkeypatch, capsys):
    args, project = delivery_config(tmp_path)
    monkeypatch.setenv("VANGUARD_TEST_KEY", "synthetic")
    ledger = Memory(tmp_path / ".vanguard/memory.sqlite3")
    ledger.put("one", project, "Private ledger wording", "local/one.json")
    selection = tmp_path / "selection.json"
    selection.write_text(json.dumps([
        {"project": project, "id": "one",
         "export_content": "Verified at local/one.json; api_key=synthetic-credential"}
    ]), encoding="utf-8")
    posted = []
    connected = False

    class Client:
        def __init__(self, **options):
            if not connected:
                raise TimeoutError("preflight failed")

        def peer(self, name):
            return self

        def session(self, name):
            return self

        def message(self, content, *, metadata):
            return SimpleNamespace(content=content, metadata=metadata)

        def add_messages(self, messages):
            posted.extend(messages)
            return messages

    monkeypatch.setattr("honcho.Honcho", Client)

    def run(action, *options):
        assert invoke([*args, action, "--repo", project, *options]) == 0
        return json.loads(capsys.readouterr().out)

    run("migrate", "--from-export", str(selection))
    assert run("flush")["actions"][0]["state"] == "retryable"
    assert posted == []
    connected = True
    assert run("retry")["actions"][0]["state"] == "sent"
    assert [message.content for message in posted] == ["Verified at [redacted]; api_key=[redacted]"]
    assert run("retry")["actions"] == []


def test_cli_runner_receives_verified_honcho_recall_without_uploading(tmp_path, monkeypatch, capsys):
    args, _ = delivery_config(tmp_path)
    config = tmp_path / "harness.toml"
    with config.open("a", encoding="utf-8") as fp:
        fp.write('\n[profiles.local]\nbackend = "local"\n')
    repo = tmp_path / "user-repo"
    repo.mkdir()
    git(repo, "init", "-b", "main")
    git(repo, "-c", "user.name=Test", "-c", "user.email=test@localhost",
        "commit", "--allow-empty", "-m", "initial")
    project = str(repo.resolve())
    plan = tmp_path / "plan.json"
    plan.write_text(json.dumps({"version": 1, "name": "Memory fixture", "spec": "Write a marker",
                                "tasks": [{"id": "one", "title": "Recover execution",
                                           "prompt": "Write one.txt", "paths": ["one.txt"],
                                           "checks": [["{python}", "-c", "open('one.txt').read()"]]}],
                                "integration_checks": [["{python}", "-c", "open('one.txt').read()"]]}),
                    encoding="utf-8")
    fact = ("seed", project, "Checkpoint restored", "local/seed.json")
    Memory(tmp_path / ".vanguard/memory.sqlite3").put(*fact)
    monkeypatch.setenv("VANGUARD_TEST_KEY", "synthetic")
    observed, searches = [], []

    def search(request, *, timeout):
        searches.append(json.loads(request.data)["query"])
        return BytesIO(json.dumps([{"metadata": reference(project, fact[0], *fact[2:])}]).encode())

    def no_upload(**kwargs):
        raise AssertionError("Runner attempted a delivery")

    def worker(task, directory, context):
        observed.extend(context["memory"])
        (directory / "one.txt").write_text("ok", encoding="utf-8")
        return {"summary": "fixture"}

    monkeypatch.setattr("urllib.request.urlopen", search)
    monkeypatch.setattr("honcho.Honcho", no_upload)
    monkeypatch.setattr("vanguard.cli.worker_for", lambda *args: worker)
    assert main([*args[:2], "run", str(plan), "--repo", project, "--profile", "local"]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "complete"
    assert searches == ["Recover execution"]
    assert [entry["evidence"] for entry in observed] == ["local/seed.json"]
    assert main([*args, "flush", "--repo", project, "--dry-run"]) == 0
    assert json.loads(capsys.readouterr().out)["actions"] == []
