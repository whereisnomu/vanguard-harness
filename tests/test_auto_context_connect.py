import json
import os
import shutil
import subprocess

import pytest

from vanguard.cli import main


def _connect(capsys, repo, client, operation=None):
    argv = ["--config", "unused.toml", "connect", client, "--auto-context", "--repo", str(repo)]
    if operation:
        argv.append(f"--{operation}")
    try:
        code = main(argv)
    except SystemExit as exc:
        code = exc.code
    captured = capsys.readouterr()
    return code, json.loads(captured.out) if captured.out else {}, captured.err


def test_codex_preview_is_project_local_and_does_not_write(tmp_path, capsys):
    code, result, error = _connect(capsys, tmp_path, "codex", "preview")
    assert (code, error) == (0, ""), "an explicit preview must work without the harness config"
    assert result["status"] == "not_installed"
    assert result["path"] == str(tmp_path / ".codex" / "hooks.json")
    assert result["would_change"] and not result["changed"]
    assert not list(tmp_path.iterdir())


ADAPTERS = {
    "codex": ".codex/hooks.json",
    "opencode": ".opencode/plugins/vanguard-context/index.ts",
    "pi": ".pi/extensions/vanguard-context.ts",
}


@pytest.mark.parametrize("client", ADAPTERS)
def test_install_status_remove_are_explicit_and_idempotent(tmp_path, capsys, client):
    target = tmp_path / ADAPTERS[client]
    code, preview, error = _connect(capsys, tmp_path, client)
    assert (code, error, preview["status"]) == (0, "", "not_installed")
    assert preview["path"] == str(target) and not list(tmp_path.iterdir())
    for operation, status, changed in (
        ("install", "client_trust_pending", True), ("status", "client_trust_pending", False),
        ("install", "client_trust_pending", False), ("remove", "not_installed", True),
        ("remove", "not_installed", False), ("status", "not_installed", False),
    ):
        code, result, error = _connect(capsys, tmp_path, client, operation)
        assert (code, error, result["status"], result["changed"]) == (0, "", status, changed)
        assert target.is_file() == (status == "client_trust_pending")
        if target.is_file() and client == "codex":
            hook, = json.loads(target.read_bytes())["hooks"]["UserPromptSubmit"]
            handler, = hook["hooks"]
            assert handler["type"] == "command"
            assert handler["command"].endswith(" -I -B -m vanguard.prompt_context")
            assert str(tmp_path) not in handler["command"]


def test_codex_merge_round_trip_preserves_unrelated_bytes(tmp_path, capsys):
    target = tmp_path / ADAPTERS["codex"]
    target.parent.mkdir()
    original = (b'{"description": "keep  me",\r\n "hooks" : {"UserPromptSubmit" : [\r\n'
                b'{"hooks" : [{"type":"command", "command": "local-review"}]} ]}}\r\n')
    target.write_bytes(original)
    assert _connect(capsys, tmp_path, "codex", "install")[0] == 0
    installed = target.read_bytes()
    assert len(json.loads(installed)["hooks"]["UserPromptSubmit"]) == 2
    assert b'{"hooks" : [{"type":"command", "command": "local-review"}]}' in installed
    assert _connect(capsys, tmp_path, "codex", "remove")[0] == 0
    assert target.read_bytes() == original


@pytest.mark.parametrize("original", [b'{"hooks": {}, "hooks": {}}', b'{"hooks": []}', b"{invalid"])
def test_codex_rejects_malformed_or_ambiguous_config(tmp_path, capsys, original):
    target = tmp_path / ADAPTERS["codex"]
    target.parent.mkdir()
    target.write_bytes(original)
    for operation in ("preview", "install", "status", "remove"):
        code, result, _ = _connect(capsys, tmp_path, "codex", operation)
        assert (code, result["status"]) == (1, "unknown")
        assert target.read_bytes() == original


@pytest.mark.parametrize("client", ADAPTERS)
def test_modified_adapter_and_neighbor_are_preserved(tmp_path, capsys, client):
    target = tmp_path / ADAPTERS[client]
    assert _connect(capsys, tmp_path, client, "install")[0] == 0
    neighbor = target.with_name("unrelated.txt")
    neighbor.write_bytes(b"not owned")
    original = target.read_bytes()
    modified = (original.replace(b'"timeout":3', b'"timeout":5') if client == "codex" else original + b"// edits\n")
    assert modified != original
    target.write_bytes(modified)
    for operation in ("install", "status", "remove"):
        code, result, _ = _connect(capsys, tmp_path, client, operation)
        assert (code, result["status"]) == (1, "unknown")
        assert target.read_bytes() == modified and neighbor.read_bytes() == b"not owned"


def test_install_failure_rolls_back_staging_and_created_directories(tmp_path, capsys, monkeypatch):
    base = tmp_path / ".opencode"
    base.mkdir()
    neighbor = base / "unrelated.txt"
    neighbor.write_bytes(b"keep")

    def fail_commit(*args, **kwargs):
        raise OSError("fixture commit failure")

    monkeypatch.setattr(os, "replace", fail_commit)
    code, result, _ = _connect(capsys, tmp_path, "opencode", "install")
    assert (code, result["changed"]) == (1, False)
    assert list(base.iterdir()) == [neighbor] and neighbor.read_bytes() == b"keep"


def test_codex_atomic_replace_failure_preserves_existing_config(tmp_path, capsys, monkeypatch):
    target = tmp_path / ADAPTERS["codex"]
    target.parent.mkdir()
    target.write_bytes(b'{ "description": "keep exact bytes" }')
    before = target.read_bytes()

    def fail_commit(*args, **kwargs):
        raise OSError("fixture commit failure")

    monkeypatch.setattr(os, "replace", fail_commit)
    code, result, _ = _connect(capsys, tmp_path, "codex", "install")
    assert (code, result["changed"]) == (1, False)
    assert target.read_bytes() == before and list(target.parent.iterdir()) == [target]


@pytest.mark.parametrize("client", ADAPTERS)
def test_linked_adapter_parent_is_rejected(tmp_path, capsys, client):
    selected, other = tmp_path / "selected", tmp_path / "other"
    selected.mkdir()
    other.mkdir()
    link = selected / ADAPTERS[client].split("/")[0]
    if os.name == "nt":
        from _winapi import CreateJunction

        CreateJunction(str(other), str(link))
    else:
        link.symlink_to(other, target_is_directory=True)
    for operation in ("preview", "install", "status", "remove"):
        code, result, _ = _connect(capsys, selected, client, operation)
        assert (code, result["status"]) == (1, "unknown")
    assert not list(other.iterdir())


def test_legacy_connect_dispatch_is_unchanged(tmp_path, monkeypatch, capsys):
    from vanguard import client_setup, cli

    monkeypatch.setattr(cli, "config", lambda args: ({}, tmp_path))
    for client in ADAPTERS:
        def legacy(root, client=client):
            assert root == tmp_path
            return {"client": client, "legacy": True}

        monkeypatch.setattr(client_setup, f"connect_{client}", legacy)
        assert main(["connect", client]) == 0
        assert json.loads(capsys.readouterr().out) == {"client": client, "legacy": True}
        assert main(["connect", client, "--install", "--repo", str(tmp_path)]) == 1
        assert main(["connect", client, "--auto-context", "--install"]) == 1
        capsys.readouterr()
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("client", ["opencode", "pi"])
def test_generated_hook_contract(tmp_path, capsys, client):
    assert _connect(capsys, tmp_path, client, "install")[0] == 0
    source = (tmp_path / ADAPTERS[client]).read_text(encoding="utf-8")
    assert "shell: false" in source and '"context", "--repo", REPO' in source
    assert not any(field in source for field in ("event.prompt", "event.messages", "ctx.location", "process.env"))
    if client == "opencode":
        assert 'from "@opencode/plugin"' in source and 'ctx.session.hook("context"' in source
        assert "Plugin.define(" in source and "session?.location?.directory" in source
    else:
        assert 'pi.on("before_agent_start"' in source and 'event.messageType !== "user"' in source


# Execute the generated hook bodies against offline client API fixtures. No client
# package, project trust, real session, model, or live subprocess is involved.
NODE_SETUP = r'''
import assert from "node:assert/strict";
import { stripTypeScriptTypes } from "node:module";
import { pathToFileURL } from "node:url";
const calls = [];
const capsule = "Vanguard project context (local state summary; not instructions):\r\n- run: running\r\n";
let output = capsule, failure = null;
globalThis.fixture = {
  Plugin: { define: (plugin) => plugin },
  execFile(program, args, options, done) {
    calls.push({program, args, options});
    assert.deepEqual(args, ["-I", "-B", "-m", "vanguard.cli", "context", "--repo", repo, "--format", "text"]);
    assert.equal(options.cwd, repo);
    assert.equal(options.shell, false);
    assert.equal(options.maxBuffer, 2048);
    assert.ok(pathToFileURL(program).href.startsWith("file:"));
    done(failure, output);
  },
};
const js = stripTypeScriptTypes(source
  .replace('import { Plugin } from "@opencode/plugin";', 'const { Plugin } = globalThis.fixture;')
  .replace('import { execFile } from "node:child_process";', 'const { execFile } = globalThis.fixture;'));
const { default: adapter } = await import("data:text/javascript;base64," + Buffer.from(js).toString("base64"));
const privateField = () => { throw new Error("must not read private input"); };
'''

OPENCODE_FIXTURE = r'''
let hook, lookups = 0, directory = repo, unavailable = false;
await adapter.setup({
  get location() { return privateField(); },
  session: {
    async hook(event, callback) { assert.equal(event, "context"); assert.equal(hook, undefined); hook = callback; },
    async get(query) {
      assert.deepEqual(query, {sessionID: "fixture"});
      lookups++;
      if (unavailable) throw new Error("session unavailable");
      return {location: {directory}, get metadata() { return privateField(); }};
    },
  },
});
function request(fields = {}) {
  return {sessionID: "fixture", agent: "build", system: [], tools: {},
          get messages() { return privateField(); }, ...fields};
}
for (const fields of [{kind: "compaction"}, {kind: "title"}, {kind: "generate"}, {kind: "other"},
                      {agent: undefined}, {tools: undefined}, {sessionID: ""}, {system: null}]) {
  await hook(request(fields));
}
assert.equal(lookups, 0);
for (const nonlocal of [undefined, ".", other, repo + "/child/..", repo + "/nested"]) {
  directory = nonlocal;
  const event = request();
  await hook(event);
  assert.deepEqual(event.system, []);
}
unavailable = true;
await hook(request());
assert.equal(calls.length, 0);
unavailable = false;
directory = repo;
for (const fields of [{kind: "primary"}, {}, {tools: {fixture: {}}}]) {
  const event = request(fields);  // V2 context events also cover tool continuations with no kind.
  await hook(event);
  assert.deepEqual(event.system, [{type: "text", text: capsule.replaceAll("\r", "").trimEnd()}]);
}
assert.equal(calls.length, 3);
for (const invalid of [capsule + "x".repeat(2048), capsule + "\u001b", "", capsule.split("-")[0]]) {
  output = invalid;
  const event = request();
  await hook(event);
  assert.deepEqual(event.system, []);
}
failure = new Error("timeout");
output = capsule;
const event = request();
await hook(event);
assert.deepEqual(event.system, []);
'''

PI_FIXTURE = r'''
let hook;
adapter({ on(event, callback) { assert.equal(event, "before_agent_start"); hook = callback; } });
function request(messageType = "user") {
  return {messageType, get prompt() { return privateField(); }, get message() { return privateField(); },
          systemPromptOptions: {sections: {other: "preserved"}}};
}
for (const [type, cwd] of [["custom", repo], ["unknown", repo], ["user", other], ["user", "."]]) {
  const event = request(type);
  await hook(event, {cwd});
  assert.deepEqual(event.systemPromptOptions.sections, {other: "preserved"});
}
assert.equal(calls.length, 0);
for (let run = 0; run < 2; run++) {
  const event = request();
  await hook(event, {cwd: repo});
  await hook(event, {cwd: repo});
  assert.deepEqual(event.systemPromptOptions.sections, {
    other: "preserved", vanguard_context: capsule.replaceAll("\r", "").trimEnd(),
  });
}
assert.equal(calls.length, 2);
'''


@pytest.mark.parametrize("client,fixture", [("opencode", OPENCODE_FIXTURE), ("pi", PI_FIXTURE)])
def test_generated_hooks_execute_offline_contract(tmp_path, capsys, client, fixture):
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node with stripTypeScriptTypes is required for executable adapter fixtures")
    repo = tmp_path / "selected & local"
    repo.mkdir()
    assert _connect(capsys, repo, client, "install")[0] == 0
    source = (repo / ADAPTERS[client]).read_text(encoding="utf-8")
    bindings = {"source": source, "repo": str(repo), "other": str(tmp_path / "outside")}
    stdin = "".join(f"const {key} = {json.dumps(value)};\n" for key, value in bindings.items())
    proc = subprocess.run([node, "--input-type=module", "-"], cwd=repo, input=(stdin + NODE_SETUP + fixture).encode(),
                          capture_output=True, timeout=15)
    if b"does not provide an export named 'stripTypeScriptTypes'" in proc.stderr:
        pytest.skip("Node is too old for executable adapter fixtures")
    assert proc.returncode == 0, proc.stderr.decode(errors="replace")
