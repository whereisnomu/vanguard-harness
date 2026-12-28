import hashlib
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

from vanguard.coordination import CoordinationConflict, CoordinationError, ProjectCoordinator


def setup_coordinator(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    return ProjectCoordinator(tmp_path / "storage", repo)


def write_registry(coordinator, identity, claims):
    coordinator.registry_path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps({"version": 1, "repo": identity, "claims": claims}).encode()
    coordinator.registry_path.write_bytes(raw)
    return raw


def claim(pid, owner=None):
    return {
        "run_id": f"run-{pid}", "run_dir": "run", "pid": pid,
        "owner": owner or f"{socket.gethostname()}:{pid}:test",
        "paths": ["src/"], "heartbeat_at": "2026-01-01T00:00:00+00:00",
        "lease_until": time.time() - 10,
    }


def test_foreign_live_or_unknown_owners_cannot_be_recovered(tmp_path):
    coordinator = setup_coordinator(tmp_path)
    for owner in (claim(os.getpid()), claim(os.getpid(), "remote:123:test")):
        raw = write_registry(coordinator, "foreign", [owner])
        diagnostic = coordinator.registry_diagnostic()
        assert diagnostic["status"] == "identity_mismatch"
        assert diagnostic["sha256"] == hashlib.sha256(raw).hexdigest()
        with pytest.raises(CoordinationError):
            coordinator.recover_registry(diagnostic["sha256"], approve=True)
        with pytest.raises(CoordinationError):
            coordinator.acquire("new", tmp_path, ["docs/"])
        assert coordinator.registry_path.read_bytes() == raw


def test_recovery_requires_approval_matching_digest_and_preserves_backup(tmp_path):
    coordinator = setup_coordinator(tmp_path)
    dead = subprocess.Popen([sys.executable, "-c", "pass"])
    dead.wait(timeout=30)
    raw = write_registry(coordinator, "foreign", [claim(dead.pid)])
    diagnostic = coordinator.registry_diagnostic()
    digest = hashlib.sha256(raw).hexdigest()
    assert diagnostic["sha256"] == digest
    with pytest.raises(CoordinationError):
        coordinator.recover_registry(digest)
    with pytest.raises(CoordinationError):
        coordinator.recover_registry("0" * 64, approve=True)
    assert coordinator.registry_path.read_bytes() == raw
    result = coordinator.recover_registry(digest, approve=True)
    assert coordinator.registry_path.read_bytes() != raw
    assert Path(result["backup"]).read_bytes() == raw
    assert coordinator.active_claims(refresh=False) == []


def test_expired_unknown_claim_still_blocks_and_is_preserved(tmp_path):
    coordinator = setup_coordinator(tmp_path)
    raw = write_registry(coordinator, coordinator.identity, [claim(123, "remote:123:test")])
    assert len(coordinator.active_claims(refresh=False)) == 1
    with pytest.raises(CoordinationConflict):
        coordinator.acquire("new", tmp_path, ["src/"])
    with pytest.raises(CoordinationError):
        coordinator.recover_registry(coordinator.registry_diagnostic()["sha256"], approve=True)
    assert coordinator.registry_path.read_bytes() == raw


def test_invalid_registry_is_diagnosed_without_modification(tmp_path):
    coordinator = setup_coordinator(tmp_path)
    coordinator.registry_path.parent.mkdir(parents=True)
    coordinator.registry_path.write_bytes(b"{broken")
    diagnostic = coordinator.registry_diagnostic()
    assert diagnostic["status"] == "invalid"
    with pytest.raises(CoordinationError):
        coordinator.recover_registry(diagnostic["sha256"], approve=True)
    assert coordinator.registry_path.read_bytes() == b"{broken"


def test_recovery_keeps_live_and_unknown_claims_for_same_project(tmp_path):
    coordinator = setup_coordinator(tmp_path)
    dead = subprocess.Popen([sys.executable, "-c", "pass"])
    dead.wait(timeout=30)
    live = claim(os.getpid())
    unknown = claim(123, "remote:123:test")
    raw = write_registry(coordinator, coordinator.identity, [claim(dead.pid), live, unknown])
    result = coordinator.recover_registry(coordinator.registry_diagnostic()["sha256"], approve=True)
    assert result["removed"] == 1
    assert Path(result["backup"]).read_bytes() == raw
    assert [row["owner"] for row in coordinator.active_claims()] == [live["owner"], unknown["owner"]]


def test_cli_diagnosis_and_approval_gate(tmp_path, capsys):
    from vanguard.cli import main

    coordinator = setup_coordinator(tmp_path)
    raw = write_registry(coordinator, "foreign", [])
    config = tmp_path / "harness.toml"
    config.write_text("", encoding="utf-8")
    args = ["--config", str(config), "coordination-diagnose", "--repo", str(coordinator.repo)]
    # Non-Git registry storage is configuration-scoped.
    configured = ProjectCoordinator(config.parent / ".vanguard", coordinator.repo)
    configured.registry_path.parent.mkdir(parents=True, exist_ok=True)
    configured.registry_path.write_bytes(raw)
    assert main(args) == 0
    digest = json.loads(capsys.readouterr().out)["sha256"]
    recover = ["--config", str(config), "coordination-recover", "--repo", str(coordinator.repo),
               "--expected-sha256", digest]
    assert main(recover) == 1
    assert configured.registry_path.read_bytes() == raw
    assert main([*recover, "--approve"]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "recovered"
