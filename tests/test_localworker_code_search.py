import json
import os
import stat
from pathlib import Path
from types import SimpleNamespace

import pytest

from vanguard import code_search
from vanguard.agents import LocalWorker, private
from vanguard.dispatch_evidence import DispatchJournal, DispatchStopped, TaskDispatch


def test_worker_search_returns_literal_scoped_matches(tmp_path):
    (tmp_path / "allowed.txt").write_text("no\n[ёж].*\nend\n", encoding="utf-8")
    (tmp_path / "outside.txt").write_text("[ёж].*\n", encoding="utf-8")
    worker = LocalWorker(None)
    task = {"paths": ["allowed.txt"]}

    try:
        result = worker.dispatch("search_code", {"query": "[ёж].*"}, task, tmp_path, {})
    except ValueError as error:
        result = {"error": str(error)}

    assert result.get("matches") == [
        {"path": "allowed.txt", "line": 2, "context_start": 1, "context": ["no", "[ёж].*", "end"]}
    ], result
    assert result["complete"] is True


def search(root, scopes, query="needle", **kwargs):
    return code_search.search_code(root, scopes, query, private=private, **kwargs)


def put(root, path, text: str | bytes = "needle"):
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(text, bytes):
        target.write_bytes(text)
    else:
        target.write_text(text, encoding="utf-8", newline="")
    return target


def test_query_boundaries_utf8_case_and_line_context(tmp_path):
    put(tmp_path, "code.txt", "\ufeffa\r\nb\r\nёж\nc\nd\nЁЖ\n" + "界" * 256)
    result = search(tmp_path, ["code.txt"], "ёж", context_lines=2)
    assert result["matches"] == [{"path": "code.txt", "line": 3, "context_start": 1,
                                  "context": ["a", "b", "ёж", "c", "d"]}]
    result = search(tmp_path, ["code.txt"], "界" * 256, context_lines=0)
    assert result["matches"] == [{"path": "code.txt", "line": 7, "context_start": 7,
                                  "context": ["界" * 256]}]
    assert search(tmp_path, ["code.txt"], "a")["matches"][0]["line"] == 1


@pytest.mark.parametrize("query", ["", "x" * 257, "x\nx", "x\rx", "x\u2028x", "\ud800", 12, None])
def test_invalid_query(tmp_path, query):
    with pytest.raises(ValueError):
        search(tmp_path, ["never-open"], query)


@pytest.mark.parametrize("params", [{"context_lines": n} for n in (-1, 3, True, 1.0)]
                         + [{"max_results": n} for n in (0, 41, True, "1")])
def test_invalid_limits(tmp_path, params):
    with pytest.raises(ValueError):
        search(tmp_path, ["never-open"], **params)


def test_empty_complete_and_missing_incomplete(tmp_path):
    put(tmp_path, "empty", "")
    put(tmp_path, "silent", "no match")
    complete = search(tmp_path, ["empty", "silent"])
    assert (complete["matches"], complete["complete"], complete["reasons"]) == ([], True, [])
    assert complete["files"] == 2
    incomplete = search(tmp_path, ["empty", "missing"])
    assert (incomplete["matches"], incomplete["complete"], incomplete["reasons"]) == ([], False, ["missing_path"])


def test_search_does_not_follow_a_replaced_parent_between_owned_files(tmp_path):
    put(tmp_path, "src/a.txt", "needle original")
    put(tmp_path, "src/b.txt", "needle original second")
    put(tmp_path, "decoy/b.txt", "needle private replacement")
    replaced = False

    def replace_parent(path, observation):
        nonlocal replaced
        if path != "src/a.txt":
            return
        try:
            (tmp_path / "src").rename(tmp_path / "old-src")
        except PermissionError:
            # Windows may prevent renaming a pinned directory.
            return
        (tmp_path / "decoy").rename(tmp_path / "src")
        replaced = True

    result = search(tmp_path, ["src/a.txt", "src/b.txt"], observe=replace_parent)
    assert "private replacement" not in json.dumps(result)
    if replaced:
        assert "changed_directory" in result["reasons"]


def test_search_discards_data_when_parent_changes_during_read(tmp_path, monkeypatch):
    put(tmp_path, "src/a.txt", "needle original")
    put(tmp_path, "decoy/a.txt", "needle private replacement")
    read = code_search.read_file_bytes

    def replace_after_read(*args):
        data = read(*args)
        try:
            (tmp_path / "src").rename(tmp_path / "old-src")
        except PermissionError:
            pytest.skip("directory renaming is blocked while pinned")
        (tmp_path / "decoy").rename(tmp_path / "src")
        return data

    monkeypatch.setattr(code_search, "read_file_bytes", replace_after_read)
    observations = []
    result = search(tmp_path, ["src/a.txt"], observe=lambda *args: observations.append(args))
    assert result["matches"] == []
    assert result["reasons"] == ["changed_directory"]
    assert observations == []


def test_reused_ancestry_preserves_search_results_and_limits(tmp_path):
    for path in ("src/a.txt", "src/b.txt", "src/nested/c.txt", "other/d.txt"):
        put(tmp_path, path, "needle\nneedle")
    scopes = ["src/a.txt", "src/b.txt", "src/nested/", "other/d.txt", "src/missing.txt"]
    for limit in (1, 3, 20):
        original = code_search._search_code(tmp_path, scopes, "needle", private=private,
                                            max_results=limit, reuse_directories=False)
        assert search(tmp_path, scopes, max_results=limit) == original


def test_search_cannot_disable_directory_checks_from_tool_arguments(tmp_path):
    put(tmp_path, "src/a.txt")
    with pytest.raises(TypeError):
        search(tmp_path, ["src/a.txt"], reuse_directories=False)


def test_scope_intersection_without_enumerating_siblings(tmp_path, monkeypatch):
    put(tmp_path, "src/a/owned")
    put(tmp_path, "src/a/outside")
    put(tmp_path, "src/b/owned")
    put(tmp_path, "src/b/deep/owned")
    put(tmp_path, "elsewhere")
    paths = ["src/a/owned", "src/b/", "src/b/deep/owned"]
    assert {m["path"] for m in search(tmp_path, paths)["matches"]} == {
        "src/a/owned", "src/b/owned", "src/b/deep/owned"}

    def forbidden(*args):
        pytest.fail("a request wider than literal files must not enumerate their siblings")

    with monkeypatch.context() as patch:
        patch.setattr(os, "scandir", forbidden)
        for requested in ("src", "src/a", "src/a/owned"):
            result = search(tmp_path, ["src/a/owned"], path=requested)
            assert [m["path"] for m in result["matches"]] == ["src/a/owned"]
        assert [m["path"] for m in search(tmp_path, paths, path="src/b/owned")["matches"]] == ["src/b/owned"]
    assert [m["path"] for m in search(tmp_path, paths, path="src/b/deep/")["matches"]] == ["src/b/deep/owned"]
    assert search(tmp_path, ["src/a"])["reasons"] == ["directory_not_owned"]


@pytest.mark.parametrize("path", ["outside", "../src", "src/../other", "/src", "C:/src", "src\\x", "src//x",
                                  "src/./x", "src/x.", "src/NUL", "src/x:stream", "src/*", "src/x\x00",
                                  "src/.git", "src/.ENV", "src/.ruff_cache", 9])
def test_invalid_or_outside_path(tmp_path, path):
    with pytest.raises(ValueError):
        search(tmp_path, ["src/"], path=path)


def test_private_trees_are_not_opened_and_non_text_is_not_returned(tmp_path, monkeypatch):
    for path in (".git/info", ".vanguard/run", ".venv/pkg", ".tools/app", ".ENV/sentinel", ".cache/cache",
                 ".ruff_cache/cache", "NODE_MODULES/package", ".ssh/config", "cert.PEM"):
        put(tmp_path, "src/" + path, "needle private sentinel")
    put(tmp_path, "src/binary", b"needle BINARY_SENTINEL\x00")
    put(tmp_path, "src/bad", b"needle INVALID_SENTINEL\xff")
    put(tmp_path, "src/public")
    original = code_search.entry_stat

    def observe_stat(path, parent_fd):
        assert path.name in ("src", "binary", "bad", "public")
        return original(path, parent_fd)

    monkeypatch.setattr(code_search, "entry_stat", observe_stat)
    result = search(tmp_path, ["src/"])
    assert result["reasons"] == ["binary_file", "invalid_utf8", "private_entry"]
    assert [m["path"] for m in result["matches"]] == ["src/public"]
    assert "SENTINEL" not in json.dumps(result)


def test_native_symlinks_leaf_and_intermediate(tmp_path):
    target = put(tmp_path, "outside/file")
    tree = tmp_path / "src"
    tree.mkdir()
    try:
        (tree / "file_link").symlink_to(target)
        (tree / "dir_link").symlink_to(target.parent, target_is_directory=True)
    except OSError as error:
        pytest.skip(f"native symlinks are unavailable: {error.winerror if os.name == 'nt' else error.errno}")
    for scopes in (["src/"], ["src/file_link"], ["src/dir_link/file"]):
        result = search(tmp_path, scopes)
        assert result["reasons"] == ["linked_entry"]
        assert result["bytes_read"] == 0


def test_changed_directory_target_is_skipped_before_enumeration(tmp_path, monkeypatch):
    put(tmp_path, "src/original.txt", "no match")
    put(tmp_path, "decoy/secret.txt", "needle private directory")
    real_open = os.open
    swapped = False

    if os.name == "nt":
        from contextlib import contextmanager

        replacement_info = (tmp_path / "decoy").lstat()
        opened = False
        real_windows_handle = code_search.windows_handle

        @contextmanager
        def fake_windows_handle(path, *, read=False, directory=False, pin_directory=False):
            nonlocal opened
            with real_windows_handle(path, read=read, directory=directory,
                                     pin_directory=pin_directory) as handle:
                if path == tmp_path / "src":
                    opened = True
                yield handle

        real_lstat = Path.lstat

        def replacement_lstat(path):
            if path == tmp_path / "src" and opened:
                return replacement_info
            return real_lstat(path)

        monkeypatch.setattr(code_search, "windows_handle", fake_windows_handle)
        monkeypatch.setattr(Path, "lstat", replacement_lstat)
    else:
        def replace_before_open(path, flags, mode=0o777, *, dir_fd=None):
            nonlocal swapped
            if path == "src" and dir_fd is not None and not swapped:
                swapped = True
                os.rename("src", "src-original", src_dir_fd=dir_fd, dst_dir_fd=dir_fd)
                os.rename("decoy", "src", src_dir_fd=dir_fd, dst_dir_fd=dir_fd)
            if mode == 0o777:
                return real_open(path, flags, dir_fd=dir_fd)
            return real_open(path, flags, mode, dir_fd=dir_fd)

        monkeypatch.setattr(os, "open", replace_before_open)

    result = search(tmp_path, ["src/"])

    assert result["matches"] == []
    assert result["bytes_read"] == 0
    assert result["reasons"] == ["changed_directory"]
    if os.name != "nt":
        assert swapped


@pytest.mark.skipif(os.name != "nt", reason="Windows junction test")
def test_native_windows_junction_leaf_and_intermediate(tmp_path):
    import _winapi

    target = put(tmp_path, "outside/file")
    tree = tmp_path / "src"
    tree.mkdir()
    try:
        _winapi.CreateJunction(str(target.parent), str(tree / "junction"))
    except (AttributeError, OSError) as error:
        pytest.skip(f"native junction unavailable: {type(error).__name__}")
    for scopes in (["src/"], ["src/junction/"], ["src/junction/file"]):
        result = search(tmp_path, scopes)
        assert result["reasons"] == ["linked_entry"]
        assert result["bytes_read"] == 0


def test_simulated_reparse_attribute_on_intermediate_component(tmp_path, monkeypatch):
    put(tmp_path, "src/marked/file")
    if os.name == "nt":
        real_stat = Path.lstat

        def fake_lstat(path):
            if path.name == "marked":
                return SimpleNamespace(st_mode=stat.S_IFDIR, st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)
            return real_stat(path)

        monkeypatch.setattr(Path, "lstat", fake_lstat)
    else:
        real_stat = os.stat

        def fake_stat(path, *args, **kwargs):
            if path == "marked" and kwargs.get("dir_fd") is not None:
                return SimpleNamespace(st_mode=stat.S_IFDIR, st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)
            return real_stat(path, *args, **kwargs)

        monkeypatch.setattr(os, "stat", fake_stat)
    result = search(tmp_path, ["src/marked/file"])
    assert result["reasons"] == ["linked_entry"]
    assert result["bytes_read"] == 0


def test_hardlinked_file_is_not_read(tmp_path):
    secret_fixture = put(tmp_path, ".env.test")
    os.link(secret_fixture, tmp_path / "owned")
    result = search(tmp_path, ["owned"])
    assert (result["matches"], result["bytes_read"], result["reasons"]) == ([], 0, ["hardlinked_file"])


def test_entry_budget_is_reported_as_incomplete(tmp_path):
    for i in range(1001):
        put(tmp_path, f"src/.env{i}", "")

    result = search(tmp_path, ["src/"])

    assert result["entries"] == 1000
    assert result["files"] == 0 and result["matches"] == []
    assert not result["complete"] and result["reasons"] == ["entry_limit", "private_entry"]


def test_file_budget_counts_files_without_matches(tmp_path):
    for i in range(201):
        put(tmp_path, f"src/{i:03}.txt", "-")
    observed = {}
    result = search(tmp_path, ["src/"], observe=observed.__setitem__)
    assert result["files"] == len(observed) == result["bytes_read"] == 200
    assert not result["complete"] and result["matches"] == [] and result["reasons"] == ["file_limit"]


def test_actual_read_limits_and_no_second_read_to_track(tmp_path, monkeypatch):
    data = b"-" * (2 * 1024 * 1024)
    for i in range(4):
        put(tmp_path, f"{i}.txt", data)
    put(tmp_path, "oversize.txt", data + b"!")
    put(tmp_path, "tail.txt", "needle")
    real_read = os.read
    actual = 0

    def read(fd, count):
        nonlocal actual
        assert actual + count <= 8 * 1024 * 1024
        result = real_read(fd, count)
        actual += len(result)
        return result

    with monkeypatch.context() as patch:
        patch.setattr(os, "read", read)
        seen = {}
        result = search(tmp_path, ["0.txt", "1.txt", "2.txt", "3.txt", "oversize.txt", "tail.txt"],
                        observe=seen.__setitem__)
    assert result["bytes_read"] == actual == 8 * 1024 * 1024
    assert result["files"] == len(seen) == 6
    assert all(seen[f"{i}.txt"]["sha256"] for i in range(4))
    assert all(seen[name]["sha256"] is None for name in ("oversize.txt", "tail.txt"))
    assert result["matches"] == [] and result["reasons"] == ["byte_limit", "file_size_limit"]


def test_short_read_accounts_actual_bytes_and_reports_change(tmp_path, monkeypatch):
    put(tmp_path, "code", b"needle")
    real_read = os.read
    with monkeypatch.context() as patch:
        patch.setattr(os, "read", lambda fd, count: real_read(fd, 2) if count == 6 else b"")
        result = search(tmp_path, ["code"])
    assert result["bytes_read"] == 2 and result["matches"] == []
    assert result["reasons"] == ["changed_file"]


def test_unreadable_entry_reports_incomplete_without_os_detail(tmp_path, monkeypatch):
    put(tmp_path, "code", b"needle")

    def read(*args):
        raise PermissionError("private diagnostic sentinel")

    with monkeypatch.context() as patch:
        patch.setattr(os, "read", read)
        result = search(tmp_path, ["code"])
    assert result["matches"] == [] and result["reasons"] == ["unreadable_entry"]
    assert "sentinel" not in json.dumps(result)


@pytest.mark.parametrize(("limit", "count"), [(None, 20), (1, 1), (40, 40)])
def test_result_limit_reports_only_an_actual_omission(tmp_path, limit, count):
    path = put(tmp_path, "code", "needle\n" * count)
    kwargs = {} if limit is None else {"max_results": limit}
    assert search(tmp_path, ["code"], **kwargs)["complete"] is True
    path.write_text("needle\n" * (count + 1), encoding="utf-8")
    result = search(tmp_path, ["code"], **kwargs)
    assert len(result["matches"]) == count
    assert not result["complete"] and result["reasons"] == ["result_limit"]


def test_full_serialized_response_budget_including_multibyte_context(tmp_path):
    put(tmp_path, "code", ("needle\\\"" + "界" * 600 + "\n") * 40)
    put(tmp_path, "other", "")
    result = search(tmp_path, ["code", "missing", "other"], context_lines=2, max_results=40)
    serialized = json.dumps(result, ensure_ascii=False)
    assert "界" in serialized
    assert 4000 < len(serialized.encode("utf-8")) <= 12000
    assert 0 < len(result["matches"]) <= 40
    assert not result["complete"] and "response_limit" in result["reasons"]
    assert all(any("needle" in line for line in m["context"]) for m in result["matches"])


def call(name, **args):
    return {"role": "assistant", "tool_calls": [
        {"id": name, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}


def policy(root):
    state = {"run_id": "test", "tasks": {"search": {"attempt": 1, "envelope_sha256": "fixture"}}}
    envelope = {"run_id": "test", "task_id": "search", "policy_version": 1, "risk_tier": "low",
                "data_class": "public", "allowed_tools": ["search_code", "edit_file"], "budgets": {"max_cost": None}}
    return TaskDispatch(DispatchJournal(root, state), envelope, "fixture", 1, False)


def test_worker_schema_policy_checkpoint_log_and_stale_no_match(tmp_path):
    project = tmp_path / "project"
    put(project, "src/hit", "needle")
    silent = put(project, "src/silent", "not returned")
    dispatch = policy(tmp_path)
    task = {"id": "search", "title": "Fixture search", "paths": ["src/"], "checks": []}
    context = {"spec": "Search synthetic files.", "run_dir": tmp_path, "dispatch_policy": dispatch}

    class Client:
        model = "fixture"
        turns = 0

        def complete(self, messages, tools):
            self.turns += 1
            if self.turns == 1:
                schema = next(s["function"] for s in tools if s["function"]["name"] == "search_code")
                assert schema["parameters"]["required"] == ["query"]
                return call("search_code", query="needle", path="src"), {}
            if self.turns == 2:
                result = json.loads(messages[-1]["content"])
                assert result["complete"] and [m["path"] for m in result["matches"]] == ["src/hit"]
                silent.write_text("edited elsewhere", encoding="utf-8")
                return call("edit_file", path="src/silent", old_text="edited elsewhere", new_text="overwritten"), {}
            assert "File changed since last observation" in messages[-1]["content"]
            return {"role": "assistant", "content": "Observed a stale read"}, {}

    worker = LocalWorker(Client())
    result = worker(task, project, context)
    assert silent.read_text(encoding="utf-8") == "edited elsewhere"
    checkpoint = Path(result["checkpoint"])
    journal_text = (checkpoint.parent / "journal.jsonl").read_text(encoding="utf-8")
    events = [json.loads(row) for row in journal_text.splitlines()]
    assert [(e["phase"], e.get("tool", e.get("call", {}).get("function", {}).get("name"))) for e in events] == [
        ("intent", "search_code"), ("result", "search_code"), ("result", "edit_file")]
    assert "not returned" not in journal_text
    state = json.loads(checkpoint.read_text(encoding="utf-8"))
    assert set(state["files"]) == {"src/hit", "src/silent"}
    allowed = [r for r in dispatch.journal.rows if r["kind"] == "decision" and r["operation"] == "tool"]
    assert [(r["tool"], r["decision"], r["billable"]) for r in allowed] == [
        ("search_code", "allow", False), ("edit_file", "allow", False)]
    with pytest.raises(ValueError, match="Checkpoint conflict.*src/silent"):
        worker(task, project, context)


def test_worker_policy_denies_outside_scope_before_any_read(tmp_path, monkeypatch):
    dispatch = policy(tmp_path)
    task = {"id": "search", "title": "Fixture search", "paths": ["allowed/"], "checks": []}
    context = {"spec": "Search synthetic files.", "run_dir": tmp_path, "dispatch_policy": dispatch}
    put(tmp_path, "outside.txt")

    class Client:
        model = "fixture"

        def complete(self, messages, tools):
            return call("search_code", query="needle", path="outside.txt"), {}

    def forbidden(*args, **kwargs):
        pytest.fail("dispatch must stop before calling the search reader")

    monkeypatch.setattr(code_search, "search_code", forbidden)
    with pytest.raises(DispatchStopped, match="outside_scope"):
        LocalWorker(Client())(task, tmp_path, context)
    assert dispatch.journal.rows[-1]["tool"] == "search_code"
    assert dispatch.journal.rows[-1]["decision"] == "deny"
