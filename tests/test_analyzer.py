import builtins
import hashlib
import io
import json
import os
import socket
import stat
import subprocess
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest

from vanguard import __version__, analyzer, cli, code_search
from vanguard.cli import main


def _invoke(root, capsys, fmt=None):
    argv = ["analyze", "--repo", str(root)]
    if fmt:
        argv.extend(["--format", fmt])
    try:
        result = main(argv)
    except SystemExit as exc:
        result = exc.code
    captured = capsys.readouterr()
    assert result == 0, captured.err
    assert captured.err == ""
    return captured.out


def test_analyzer_fixture_demo(tmp_path, capsys):
    doc = b"# Fixture\nSupports Codex, OpenCode, and Pi.\nPRIVATE_FIXTURE_SNIPPET\n"
    code = b"def reconcile():\n    pass\n"
    outputs = []
    for name in ("one", "another-root"):
        root = tmp_path / name
        (root / "src").mkdir(parents=True)
        (root / "README.md").write_bytes(doc)
        (root / "src" / "resume.py").write_bytes(code)
        pair = (_invoke(root, capsys, "json"), _invoke(root, capsys))
        assert pair == (_invoke(root, capsys, "json"), _invoke(root, capsys, "markdown"))
        outputs.append(pair)
    assert outputs[0] == outputs[1]
    raw, markdown = outputs[0]
    report = json.loads(raw)
    assert report["schema_version"] == 1
    assert report["rubric_version"] == "vanguard-ai-analyzer/1.0.0"
    assert report["analyzer_version"] == __version__
    assert report["scan"]["complete"] is True
    limits = report["scan"]["limits"]
    assert (limits["files"], limits["file_bytes"], limits["total_bytes"]) == (1000, 1048576, 10485760)
    assert set(report["coverage"]) == {
        "portability", "evaluation_validity", "reliability", "verification",
        "safety_privacy", "observability_cost", "governance_provenance",
    }
    findings = report["findings"]
    assert [row["id"] for row in findings] == sorted({row["id"] for row in findings})
    by_id = {row["id"]: row for row in findings}
    for key, status, path, line, data in (
        ("portability.client_setup", "declared", "README.md", 2, doc),
        ("reliability.resume_reconcile", "observed", "src/resume.py", 1, code),
    ):
        assert by_id[key]["status"] == status
        [locator] = by_id[key]["evidence"]
        assert locator == {"path": path, "line": line, "rule": key, "sha256": hashlib.sha256(data).hexdigest()}
    assert by_id["verification.candidate_scope"]["status"] == "not_found"
    for row in findings:
        assert f"### {row['id']}: {row['title']}" in markdown
        assert f"{row['dimension']} / {row['status']} / confidence: {row['confidence']}" in markdown
        for locator in row["evidence"]:
            assert f"{locator['path']}:{locator['line']}" in markdown
            assert locator["rule"] in markdown and locator["sha256"] in markdown
    for dimension, summary in report["coverage"].items():
        assert summary["statuses"]["tested"] == 0
        assert sum(summary["statuses"].values()) == sum(row["dimension"] == dimension for row in findings)
        assert f"- {dimension}: " in markdown
        for status, count in summary["statuses"].items():
            assert f"{status}={count}" in markdown
    for output in (raw, markdown):
        assert "PRIVATE_FIXTURE_SNIPPET" not in output
        assert str(tmp_path) not in output
        assert "score" not in output.lower()


def _write(root, relative, data):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def _report(root, capsys):
    return json.loads(_invoke(root, capsys, "json"))


def _finding(report, key):
    return next(row for row in report["findings"] if row["id"] == key)


def _reject(root, capsys):
    assert main(["analyze", "--repo", str(root)]) == 1
    result = capsys.readouterr()
    assert not result.out
    assert "real, readable local project directory" in result.err
    assert str(root) not in result.err


def test_empty_explicit_root_and_help(tmp_path, capsys, monkeypatch):
    root = tmp_path / "empty"
    root.mkdir()
    _write(tmp_path, "README.md", b"Codex")
    monkeypatch.chdir(root)
    assert _report(".", capsys) == _report(root, capsys)
    report = _report(root, capsys)
    assert report["scan"]["complete"] and report["scan"]["bytes_read"] == 0
    assert {row["status"] for row in report["findings"]} == {"not_found"}
    with pytest.raises(SystemExit) as exc:
        main(["analyze"])
    assert exc.value.code == 2 and "--repo" in capsys.readouterr().err
    with pytest.raises(SystemExit) as exc:
        main(["analyze", "--help"])
    assert exc.value.code == 0
    help_text = " ".join(capsys.readouterr().out.split()).lower()
    for phrase in ("analyze --repo .", "observed", "declared", "not_found", "unknown",
                   "1,000 files", "10 mib", "does not evaluate model quality or install per-request hooks"):
        assert phrase in help_text


def test_rejects_missing_file_traversal_home_and_private_roots(tmp_path, capsys, monkeypatch):
    path = _write(tmp_path, "ordinary.txt", b"Codex")
    private = tmp_path / ".codex" / "sessions" / "nested"
    _write(private, "README.md", b"Codex")
    home = tmp_path / "os-user"
    home.mkdir()
    monkeypatch.setenv("USERPROFILE" if os.name == "nt" else "HOME", str(home))
    for value in (tmp_path / "missing", path, str(tmp_path) + "/child/..", home, private):
        _reject(value, capsys)


def test_allowlist_and_no_side_effects(tmp_path, capsys, monkeypatch):
    root = tmp_path / "selected"
    allowed = {
        "README.md": b"Codex",
        "docs/setup.md": b"MCP",
        "src/module.py": b"def reconcile(): pass",
        "tests/test_case.py": b"def test_example(): pass",
        ".agents/skills/portable/SKILL.md": b"Agent Skill",
        "pyproject.toml": b'[project]\nname="fixture"',
    }
    forbidden = (
        ".git/config", ".vanguard/runs/state.json", ".tools/README.md", ".env", ".codex/config.toml",
        ".opencode/plugins/entry.ts", ".pi/extensions/current.ts", ".agents/config.md",
        "client/README.md", "tools/main.py", "misc.py", "docs/key.pem", "docs/.hidden.md",
        "docs/client-config.md", "src/.venv/main.py", "src/credentials.toml", "src/api_key.py",
        "src/apiKeys.py", "src/credentialsBackup.py", "src/token.py", "src/sessions/replay.py",
        "src/node_modules/tool.js", "src/dist/main.py", "src/secret.py", "src/project-output.blob",
        "src/home/account.py", "tests/history/test_run.py",
    )
    files = allowed | {path: b"PRIVATE_FIXTURE_CANARY\ncontamination\n" for path in forbidden}
    for relative, data in files.items():
        _write(root, relative, data)
    _write(tmp_path, "other/src/main.py", b"contamination")
    _write(tmp_path, "unrelated.toml", b"PRIVATE_FIXTURE_CANARY")
    opened, listed = set(), set()
    file_handle, scandir = analyzer.file_handle, os.scandir

    def deny(*args, **kwargs):
        pytest.fail("Analyzer attempted an external or non-scanner operation")

    def watch_file(path, *args):
        relative = path.relative_to(root).as_posix()
        assert relative in allowed, relative
        opened.add(relative)
        return file_handle(path, *args)

    def watch_dir(path):
        if isinstance(path, int):
            return scandir(path)
        relative = Path(path).relative_to(root).as_posix()
        assert relative in {"docs", "src", "tests", ".agents/skills", ".agents/skills/portable"}
        listed.add(relative)
        return scandir(path)

    def watch_os_open(path, flags, *args, **kwargs):
        assert not flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND)
        return os_open(path, flags, *args, **kwargs)

    os_open = os.open
    with monkeypatch.context() as mp:
        mp.setattr(analyzer, "file_handle", watch_file)
        mp.setattr(os, "scandir", watch_dir)
        mp.setattr(os, "open", watch_os_open)
        for owner, names in (
            (builtins, ("open",)), (io, ("open",)), (os, ("system", "mkdir", "unlink", "rename", "replace")),
            (socket, ("socket", "create_connection", "getaddrinfo")), (subprocess, ("Popen", "run")),
            (cli, ("config", "git", "run", "client_for")),
        ):
            for name in names:
                mp.setattr(owner, name, deny)
        assert main(["--config", str(tmp_path / "unrelated.toml"), "analyze", "--repo", str(root),
                     "--format", "json"]) == 0
        raw = capsys.readouterr().out
    assert opened == set(allowed)
    if os.name == "nt":
        assert listed == {"docs", "src", "tests", ".agents/skills", ".agents/skills/portable"}
    assert "PRIVATE_FIXTURE_CANARY" not in raw
    assert all(f'"{path}"' not in raw for path in forbidden)
    report = json.loads(raw)
    assert report["scan"]["omissions"]["private_entry"] > 0
    assert _finding(report, "evaluation_validity.benchmark_freshness")["status"] == "unknown"
    assert _finding(report, "verification.independent_checks")["status"] == "observed"
    assert {path.relative_to(root).as_posix(): path.read_bytes() for path in root.rglob("*") if path.is_file()} == files


def test_unreadable_malformed_oversized_and_truncated_files(tmp_path, capsys, monkeypatch):
    _write(tmp_path, "README.md", b"Codex\r\n")
    _write(tmp_path, "src/blocked.py", b"timeout")
    _write(tmp_path, "src/truncated.py", b"reconcile")
    _write(tmp_path, "src/binary.py", b"\x00reconcile")
    _write(tmp_path, "docs/invalid.md", b"\xffreconcile")
    _write(tmp_path, "docs/oversized.md", b"a" * (1024 * 1024 + 1))
    _write(tmp_path, "pyproject.toml", b"[broken\nreconcile")
    _write(tmp_path, "package.json", b'{"one":"reconcile","one":"same commit"}')
    file_handle, read = analyzer.file_handle, os.read
    truncated = None

    @contextmanager
    def open_file(path, *args):
        nonlocal truncated
        assert path.name != "oversized.md"
        if path.name == "blocked.py":
            raise PermissionError("PRIVATE_OS_DIAGNOSTIC")
        with file_handle(path, *args) as fd:
            if path.name == "truncated.py":
                truncated = fd
            try:
                yield fd
            finally:
                truncated = None

    with monkeypatch.context() as mp:
        mp.setattr(analyzer, "file_handle", open_file)
        mp.setattr(os, "read", lambda fd, size: b"" if fd == truncated else read(fd, size))
        report = _report(tmp_path, capsys)
        markdown = _invoke(tmp_path, capsys)
    assert report["scan"]["complete"] is False
    assert report["scan"]["omissions"] == {
        "binary_file": 1, "changed_file": 1, "file_size_limit": 1, "invalid_utf8": 1,
        "malformed_manifest": 2, "unreadable_entry": 1,
    }
    assert _finding(report, "portability.client_setup")["status"] == "declared"
    assert _finding(report, "reliability.resume_reconcile")["status"] == "unknown"
    assert report["coverage"]["reliability"]["uncertainty"] == {
        "unknown_criteria": 3, "incomplete_scan": True, "criteria_with_omitted_locators": 0,
    }
    for reason, count in report["scan"]["omissions"].items():
        assert f"{reason}={count}" in markdown
    assert "PRIVATE_OS_DIAGNOSTIC" not in markdown


def test_file_limit_and_deterministic_cutoff(tmp_path, capsys, monkeypatch):
    for i in reversed(range(1001)):
        _write(tmp_path, f"src/f{i:04}.py", b"reconcile" if i == 1000 else b"")
    opened = []
    original = analyzer.file_handle

    def watch(path, *args):
        opened.append(path.name)
        return original(path, *args)

    monkeypatch.setattr(analyzer, "file_handle", watch)
    report = _report(tmp_path, capsys)
    assert opened == [f"f{i:04}.py" for i in range(1000)]
    assert report["scan"]["files_discovered"] == 1000
    assert report["scan"]["omissions"] == {"file_limit": 1}
    assert _finding(report, "reliability.resume_reconcile")["status"] == "unknown"


def test_total_byte_and_entry_limits(tmp_path, capsys, monkeypatch):
    _write(tmp_path, "docs/first.md", b"Codex")
    _write(tmp_path, "docs/second.md", b"resume")
    _write(tmp_path, "docs/third.md", b"benchmark freshness")
    opened = []
    original = analyzer.file_handle

    def watch(path, *args):
        opened.append(path.name)
        return original(path, *args)

    monkeypatch.setattr(analyzer, "file_handle", watch)
    monkeypatch.setattr(analyzer, "MAX_TOTAL_BYTES", 5)
    report = _report(tmp_path, capsys)
    assert opened == ["first.md"]
    assert report["scan"]["bytes_read"] == report["scan"]["limits"]["total_bytes"] == 5
    assert report["scan"]["omissions"] == {"byte_limit": 1}
    assert _finding(report, "portability.client_setup")["status"] == "declared"
    assert _finding(report, "reliability.resume_reconcile")["status"] == "unknown"
    opened.clear()
    monkeypatch.setattr(analyzer, "MAX_ENTRIES", 2)
    report = _report(tmp_path, capsys)
    assert not opened
    assert report["scan"]["entries_listed"] == 2
    assert report["scan"]["omissions"] == {"entry_limit": 1}


def test_conflicting_signals_locator_cap_and_unsafe_names(tmp_path, capsys):
    _write(tmp_path, "README.md", b"per-request hooks\rHooks are enabled by default\r")
    _write(tmp_path, "docs/guide.md", b"# Guide\nHooks are disabled by default\n")
    _write(tmp_path, "docs/[synthetic-link].md", b"PRIVATE_FIXTURE_CANARY\n")
    for letter in "zyxw":
        _write(tmp_path, f"src/{letter}.py", b"# header\r\ndef reconcile(): pass")
    report = _report(tmp_path, capsys)
    hook = _finding(report, "portability.request_hooks")
    assert hook["status"] == "unknown" and hook["confidence"] == "low"
    assert [(item["path"], item["line"]) for item in hook["evidence"]] == [
        ("README.md", 2), ("docs/guide.md", 2),
    ]
    recovery = _finding(report, "reliability.resume_reconcile")
    assert [item["path"] for item in recovery["evidence"]] == ["src/w.py", "src/x.py", "src/y.py"]
    assert recovery["omitted_evidence_files"] == 1
    assert report["coverage"]["reliability"]["uncertainty"]["criteria_with_omitted_locators"] == 1
    markdown = _invoke(tmp_path, capsys)
    assert "Additional matching files omitted: 1" in markdown
    assert "unsafe_path=1" in markdown and "[synthetic-link]" not in markdown
    assert "Hooks are enabled by default" not in markdown


def test_symlink_root_ancestor_and_descendants(tmp_path, capsys, monkeypatch):
    outside = tmp_path / "outside"
    secret = _write(outside, "nested/README.md", b"PRIVATE_FIXTURE_CANARY\ncontamination")
    root = tmp_path / "selected"
    (root / "src").mkdir(parents=True)
    alias = tmp_path / "alias"
    try:
        alias.symlink_to(outside, target_is_directory=True)
        (root / "src/alias").symlink_to(outside, target_is_directory=True)
        (root / "src/alias.py").symlink_to(secret)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"Symlink fixture unavailable: {type(exc).__name__}")

    def deny(*args):
        pytest.fail("A linked file reached the file opener")

    monkeypatch.setattr(analyzer, "file_handle", deny)
    _reject(alias, capsys)
    _reject(alias / "nested", capsys)
    report = _report(root, capsys)
    assert report["scan"]["omissions"] == {"linked_entry": 2}
    assert report["scan"]["bytes_read"] == 0
    assert _finding(report, "evaluation_validity.benchmark_freshness")["status"] == "unknown"


@pytest.mark.skipif(os.name != "nt", reason="Windows junctions")
def test_windows_junction_root_and_descendant(tmp_path, capsys, monkeypatch):
    from _winapi import CreateJunction

    source = tmp_path / "outside"
    _write(source, "README.md", b"PRIVATE_FIXTURE_CANARY\ncontamination")
    root = tmp_path / "selected"
    root.mkdir()
    linked_root = tmp_path / "alias"
    CreateJunction(str(source), str(linked_root))
    CreateJunction(str(source), str(root / "docs"))

    def deny(*args):
        pytest.fail("A junction reached the directory enumerator")

    monkeypatch.setattr(os, "scandir", deny)
    _reject(linked_root, capsys)
    report = _report(root, capsys)
    assert report["scan"]["omissions"] == {"linked_entry": 1}
    assert report["scan"]["bytes_read"] == 0


@pytest.mark.skipif(os.name != "nt", reason="Windows reparse attributes")
def test_windows_opaque_reparse_candidates_consume_file_budget(tmp_path, capsys, monkeypatch):
    _write(tmp_path, "src/first.py", b"PRIVATE_FIXTURE_CANARY")
    _write(tmp_path, "src/second.py", b"reconcile")
    lstat = Path.lstat

    def attrs(path, *args, **kwargs):
        info = lstat(path, *args, **kwargs)
        if path.name == "first.py":
            return SimpleNamespace(st_mode=info.st_mode, st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)
        return info

    def deny(*args):
        pytest.fail("A reparse candidate or beyond-budget file reached the opener")

    monkeypatch.setattr(Path, "lstat", attrs)
    monkeypatch.setattr(analyzer, "MAX_FILES", 1)
    monkeypatch.setattr(analyzer, "file_handle", deny)
    report = _report(tmp_path, capsys)
    assert report["scan"]["omissions"] == {"file_limit": 1, "linked_entry": 1}
    assert report["scan"]["bytes_read"] == 0


@pytest.mark.skipif(os.name != "nt", reason="Windows CreateFileW boundary")
@pytest.mark.parametrize("stale", [False, True], ids=["stable", "stale-directory-entry"])
def test_windows_analyzer_only_opens_eligible_files(tmp_path, monkeypatch, stale):
    from ctypes import c_void_p, get_last_error, set_last_error

    root = tmp_path / "selected"
    accepted = b"Codex"
    _write(root, "docs/guide.v1/nested/setup.md", accepted)
    candidate = root / "docs/key.pem"
    if stale:
        candidate.mkdir(parents=True)
        replacement = _write(tmp_path, "replacement/key.pem", b"PRIVATE_FIXTURE_CANARY")
    else:
        _write(root, "docs/key.pem", b"PRIVATE_FIXTURE_CANARY")
    _write(root, "docs/output.bin", b"PRIVATE_FIXTURE_CANARY")
    _write(root, "docs/credentials.md", b"PRIVATE_FIXTURE_CANARY")
    _write(root, "docs/.env", b"PRIVATE_FIXTURE_CANARY")
    _write(root, "src", b"PRIVATE_FIXTURE_CANARY")

    api = code_search.windows_file_api()
    create, scandir, read = api.CreateFileW, os.scandir, os.read
    calls, blocks = [], []

    def watch_create(path, *args):
        handle = create(path, *args)
        error = get_last_error()
        calls.append((Path(str(path).rstrip("\\/")), handle, error, args[0]))
        set_last_error(error)
        return handle

    @contextmanager
    def listing(path):
        with scandir(path) as entries:
            captured = list(entries)
            yield iter(captured)
        if stale and Path(path) == candidate.parent:
            candidate.rename(tmp_path / "former-directory")
            replacement.rename(candidate)
            assert candidate.is_file()

    def watch_read(fd, size):
        block = read(fd, size)
        blocks.append(block)
        return block

    monkeypatch.setattr(api, "CreateFileW", watch_create)
    monkeypatch.setattr(os, "scandir", listing)
    monkeypatch.setattr(os, "read", watch_read)
    scan = analyzer.scan_project(str(root))

    invalid = c_void_p(-1).value
    key_calls = [call for call in calls if call[0] == candidate]
    assert bool(key_calls) is stale
    assert all(handle == invalid for _, handle, _, _ in key_calls)
    src_calls = [call for call in calls if call[0] == root / "src"]
    assert src_calls and all(handle == invalid for _, handle, _, _ in src_calls)
    assert blocks == [accepted]
    assert [doc.path for doc in scan.documents] == ["docs/guide.v1/nested/setup.md"]
    assert scan.metadata["bytes_read"] == len(accepted)


@pytest.mark.skipif(os.name != "nt", reason="Windows directory pin sharing")
def test_windows_root_and_ancestors_are_pinned_during_read(tmp_path, monkeypatch):
    root = tmp_path / "selected"
    _write(root, "docs/nested/guide.md", b"reconcile")
    control = tmp_path / "rename-control"
    control.mkdir()
    control.rename(tmp_path / "rename-control-moved")
    (tmp_path / "rename-control-moved").rename(control)
    read, blocks, rename_errors = os.read, [], []

    def attempt_renames(fd, size):
        for directory in (root, root / "docs", root / "docs/nested"):
            try:
                directory.rename(directory.with_name(directory.name + "-moved"))
            except OSError as exc:
                rename_errors.append(exc.winerror)
            else:
                pytest.fail(f"Pinned directory could be renamed: {directory.name}")
        block = read(fd, size)
        blocks.append(block)
        return block

    monkeypatch.setattr(os, "read", attempt_renames)
    scan = analyzer.scan_project(str(root))
    assert len(rename_errors) == 3
    assert all(error in {5, 32} for error in rename_errors)
    assert blocks == [b"reconcile"]
    assert [doc.path for doc in scan.documents] == ["docs/nested/guide.md"]


@pytest.mark.skipif(os.name != "nt", reason="Windows junction replacement boundary")
def test_windows_analyzer_rejects_junction_added_after_listing(tmp_path, monkeypatch):
    from _winapi import CreateJunction

    root = tmp_path / "selected"
    branch = root / "docs/branch"
    old = _write(branch, "old.md", b"old in-tree data")
    outside = tmp_path / "outside"
    _write(outside, "private.md", b"PRIVATE_FIXTURE_CANARY")
    scandir, read = os.scandir, os.read
    changed, blocks = False, []

    @contextmanager
    def listing(path):
        nonlocal changed
        with scandir(path) as entries:
            captured = list(entries)
            yield iter(captured)
        if Path(path) == branch.parent and not changed:
            branch.rename(tmp_path / "former-branch")
            CreateJunction(str(outside), str(branch))
            changed = True

    def watch_read(fd, size):
        block = read(fd, size)
        blocks.append(block)
        return block

    monkeypatch.setattr(os, "scandir", listing)
    monkeypatch.setattr(os, "read", watch_read)
    scan = analyzer.scan_project(str(root))
    assert changed
    assert blocks == []
    assert scan.documents == ()
    assert scan.metadata["bytes_read"] == 0
    assert scan.metadata["omissions"] == {"linked_entry": 1}
    assert old.exists() is False  # It was moved out of the selected fixture before the scan could read it.


@pytest.mark.skipif(os.name == "nt", reason="POSIX in-flight rename boundary")
def test_analyzer_drops_finding_when_ancestry_changes_during_read(tmp_path, monkeypatch):
    root = tmp_path / "selected"
    branch = root / "docs/branch"
    secret = b"PRIVATE_FIXTURE_CANARY"
    _write(branch, "old.md", secret)
    kept = _write(root, "docs/ordinary/guide.md", b"Codex")
    replacement = tmp_path / "replacement"
    _write(replacement, "new.md", b"replacement after entry snapshot")
    read, changed = os.read, False

    def swap_after_read(fd, size):
        nonlocal changed
        block = read(fd, size)
        if not changed:
            branch.rename(tmp_path / "detached-branch")
            replacement.rename(branch)
            changed = True
        return block

    monkeypatch.setattr(os, "read", swap_after_read)
    scan = analyzer.scan_project(str(root))
    assert changed
    assert [doc.path for doc in scan.documents] == [kept.relative_to(root).as_posix()]
    assert scan.metadata["omissions"] == {"changed_directory": 1}
    # The in-flight bytes may enter volatile memory; the detected change suppresses the finding.
    assert scan.metadata["bytes_read"] == len(secret) + len(b"Codex")
    assert secret not in repr(scan.documents).encode()


def test_hardlink_cannot_expose_another_root(tmp_path, capsys, monkeypatch):
    outside = _write(tmp_path, "outside/reference.py", b"PRIVATE_FIXTURE_CANARY\nreconcile")
    root = tmp_path / "selected"
    (root / "src").mkdir(parents=True)
    os.link(outside, root / "src/mirror.py")

    def deny(*args):
        pytest.fail("A hardlinked file reached the content reader")

    with monkeypatch.context() as mp:
        mp.setattr(code_search.os, "read", deny)
        report = _report(root, capsys)
    assert report["scan"]["omissions"] == {"hardlinked_file": 1}
    assert report["scan"]["bytes_read"] == 0
