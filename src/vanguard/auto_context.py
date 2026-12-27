"""Manage explicit, project-local context adapters without touching client-wide setup."""

import json
import os
import shlex
import stat
import sys
import uuid
from contextlib import ExitStack
from pathlib import Path

from .code_search import Skipped, directory_handle, entry_stat, file_handle, fingerprint
from .prompt_context import MAX_TEXT_BYTES, _reject_constant, _root, _unique_object

PATHS = {"codex": ".codex/hooks.json", "opencode": ".opencode/plugins/vanguard-context/index.ts",
         "pi": ".pi/extensions/vanguard-context.ts"}
EVENT = "UserPromptSubmit"
CODEX_MODULE = "vanguard.prompt_context"
LABEL = "Loading Vanguard project context"
MAX_CONFIG = 1024 * 1024
_JSON = json.JSONDecoder(object_pairs_hook=_unique_object, parse_constant=_reject_constant)

_JS_CAPSULE = r'''
function selectedProject(directory: unknown): boolean {
  return typeof directory === "string" && isAbsolute(directory) &&
    !directory.split(/[\\/]/).includes("..") && normalize(directory) === normalize(REPO);
}

function readCapsule(): Promise<string> {
  return new Promise((resolve) => {
    execFile(PYTHON, ["-I", "-B", "-m", "vanguard.cli", "context", "--repo", REPO, "--format", "text"], {
      cwd: REPO, shell: false, windowsHide: true, timeout: 2500, maxBuffer: MAX_BYTES, encoding: "utf8",
    }, (error, stdout) => {
      if (error || Buffer.byteLength(stdout, "utf8") > MAX_BYTES) return resolve("");
      const text = stdout.replace(/\r\n/g, "\n");
      // The shared renderer emits only printable ASCII and LF. An empty or
      // wholly unreadable capsule should add nothing to the model request.
      if (/[^\x20-\x7e\n]/.test(text) || !text.startsWith("Vanguard project context (") ||
          !text.includes("\n- ")) return resolve("");
      resolve(text.trimEnd());
    });
  });
}
'''

_OPENCODE = '''
// V2 (Desktop 2.5.1). Only context is the agent loop, including tool continuations.
export default Plugin.define({
  id: "vanguard-context",
  async setup(ctx) {
    await ctx.session.hook("context", async (event) => {
      try {
        // V2 context events have no required kind field. Any explicit kind
        // other than primary, or an unrecognized event shape, fails closed.
        if (!event || ("kind" in event && event.kind !== "primary") ||
            typeof event.sessionID !== "string" || !event.sessionID ||
            typeof event.agent !== "string" || !event.agent || !event.tools ||
            typeof event.tools !== "object" || Array.isArray(event.tools) || !Array.isArray(event.system)) return;
        const session = await ctx.session.get({ sessionID: event.sessionID }, { signal: AbortSignal.timeout(1000) });
        if (!selectedProject(session?.location?.directory)) return;
        const text = await readCapsule();
        if (text) event.system.push({ type: "text", text });
      } catch {
        // Local context is optional; do not interrupt the model request.
      }
    });
  },
});
'''

_PI = '''
export default function vanguardContext(pi: ExtensionAPI) {
  pi.on("before_agent_start", async (event, ctx) => {
    try {
      if (event.messageType !== "user" || !selectedProject(ctx.cwd)) return;
      const sections = event.systemPromptOptions?.sections;
      if (!sections || Object.hasOwn(sections, "vanguard_context")) return;
      const text = await readCapsule();
      if (text) sections.vanguard_context = text;
    } catch {
      // Never block a run because context is unavailable.
    }
  });
}
'''


def _plugin_plan(client, root, before, remove):
    client_import = ('import { Plugin } from "@opencode/plugin";' if client == "opencode" else
                     'import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";')
    expected = (
        "// Managed by Vanguard auto-context v1. Review before trusting.\n"
        f"{client_import}\n"
        'import { execFile } from "node:child_process";\n'
        'import { isAbsolute, normalize } from "node:path";\n'
        f"\nconst REPO = {json.dumps(str(root))};\nconst PYTHON = {json.dumps(_python())};\n"
        f"const MAX_BYTES = {MAX_TEXT_BYTES};\n"
        + _JS_CAPSULE + (_OPENCODE if client == "opencode" else _PI)
    ).encode("utf-8")
    if before is not None and before != expected:
        raise ValueError("An unrelated or modified adapter file was preserved")
    return before is not None, None if remove else expected


def _python():
    path = Path(sys.executable).resolve()
    if os.name == "nt" and path.name.lower() == "pythonw.exe":
        path = path.with_name("python.exe")  # The hook protocol requires stdio.
    return str(path)


def _codex_group():
    python = _python()
    if os.name == "nt":
        # Codex's default Windows command runner uses cmd.exe. Refuse paths
        # that could expand shell variables instead of invoking this executable.
        if any(c in python for c in '%!"\r\n'):
            raise ValueError("Unsupported Python path for a Codex command hook")
        command = f'"{python}"'
    else:
        command = shlex.quote(python)
    return {"hooks": [{"type": "command", "command": f"{command} -I -B -m {CODEX_MODULE}",
                       "timeout": 3, "statusMessage": LABEL}]}


def _compact(value):
    return json.dumps(value, separators=(",", ":"))


def _skip_space(text, i=0):
    while i < len(text) and text[i] in " \r\n\t":
        i += 1
    return i


def _members(text, start):
    """Spans for the direct members of an already validated JSON object or array."""
    object_ = text[start] == "{"
    i = _skip_space(text, start + 1)
    while text[i] not in "}]":
        key, value_start = None, i
        if object_:
            key, end = _JSON.raw_decode(text, i)
            colon = _skip_space(text, end)
            value_start = _skip_space(text, colon + 1)
        _, end = _JSON.raw_decode(text, value_start)
        yield key, i, value_start, end
        i = _skip_space(text, end)
        if text[i] == ",":
            i = _skip_space(text, i + 1)


def _insert(text, start, payload, nonempty):
    return text[:start + 1] + payload + ("," if nonempty else "") + text[start + 1:]


def _delete(text, members, index):
    _, begin, _, end = members[index]
    # Delete one member and just its adjacent separator, not sibling whitespace.
    if index < len(members) - 1:
        comma = _skip_space(text, end)
        return text[:begin] + text[end:comma] + text[comma + 1:]
    if index:
        comma = _skip_space(text, members[index - 1][3])
        return text[:comma] + text[comma + 1:begin] + text[end:]
    return text[:begin] + text[end:]


def _codex_plan(before, remove, *, expected=None, module=CODEX_MODULE, label=LABEL):
    expected = _codex_group() if expected is None else expected
    fresh = (_compact({"hooks": {EVENT: [expected]}}) + "\n").encode()
    if before is None:
        return False, None if remove else fresh
    try:
        text = before.decode("utf-8")
        doc = _JSON.decode(text)
    except (ValueError, RecursionError):
        raise ValueError("Malformed or ambiguous Codex hooks.json") from None
    if not isinstance(doc, dict) or not isinstance(hooks := doc.get("hooks", {}), dict):
        raise ValueError("Expected a Codex hooks object")
    owned = []
    for event, groups in hooks.items():
        if not isinstance(groups, list):
            raise ValueError("Expected a Codex hook group array")
        for index, group in enumerate(groups):
            if (not isinstance(group, dict) or not isinstance(group.get("hooks"), list)
                    or not all(isinstance(item, dict) for item in group["hooks"])):
                raise ValueError("Malformed Codex hook group")
            for item in group["hooks"]:
                if (item.get("statusMessage") == label or any(
                    module in str(item.get(key, "")) for key in ("command", "commandWindows", "command_windows")
                )):
                    if event != EVENT or group != expected:
                        raise ValueError("A modified or ambiguous Vanguard Codex hook was preserved")
                    owned.append(index)
    if len(owned) > 1:
        raise ValueError("Duplicate Vanguard Codex hooks were preserved")
    if owned and not remove or not owned and remove:
        return bool(owned), before
    if remove and before == fresh:
        return True, None

    root = _skip_space(text)
    if "hooks" not in doc:
        edited = _insert(text, root, '"hooks":' + _compact({EVENT: [expected]}), bool(doc))
    else:
        hook_start = next(value for key, _, value, _ in _members(text, root) if key == "hooks")
        if EVENT not in hooks:
            edited = _insert(text, hook_start, _compact(EVENT) + ":" + _compact([expected]), bool(hooks))
        else:
            event_start = next(value for key, _, value, _ in _members(text, hook_start) if key == EVENT)
            edited = (_delete(text, list(_members(text, event_start)), owned[0]) if remove else
                      _insert(text, event_start, _compact(expected), bool(hooks[EVENT])))
    return bool(owned), edited.encode("utf-8")


def _read(path, parent_fd):
    try:
        info = entry_stat(path, parent_fd)
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > MAX_CONFIG:
        raise ValueError("Expected a regular, unlinked adapter file within the size limit")
    with file_handle(path, parent_fd, info) as fd, os.fdopen(os.dup(fd), "rb") as stream:
        content = stream.read(MAX_CONFIG + 1)
        if len(content) != info.st_size or fingerprint(entry_stat(path, parent_fd)) != fingerprint(info):
            raise ValueError("Adapter changed during inspection")
    return content


def _write(path, parent_fd, before, after):
    target = path if parent_fd is None else path.name
    if after is None:
        if _read(path, parent_fd) != before:
            raise ValueError("Adapter changed before removal")
        os.unlink(target, dir_fd=parent_fd)
        return
    temp = path.with_name(f".vanguard-context-{uuid.uuid4().hex}.tmp")
    stage = temp if parent_fd is None else temp.name
    fd = os.open(stage, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0), 0o600,
                 dir_fd=parent_fd)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(after)
        if _read(path, parent_fd) != before:
            raise ValueError("Adapter changed before replacement")
        os.replace(stage, target, src_dir_fd=parent_fd, dst_dir_fd=parent_fd)
    finally:
        try:
            os.unlink(stage, dir_fd=parent_fd)
        except FileNotFoundError:
            pass


def _visit(directory, parent_fd, parts, operation, apply):
    if len(parts) == 1:
        path = directory / parts[0]
        return apply(_read(path, parent_fd), path, parent_fd)
    child = directory / parts[0]
    with ExitStack() as stack:
        try:
            fd = stack.enter_context(directory_handle(child, parent_fd))
        except FileNotFoundError:
            pass
        else:
            return _visit(child, fd, parts[1:], operation, apply)
    if operation != "install":
        return apply(None, None, None)
    # Roll back only directories created by this invocation, in reverse order.
    name = child if parent_fd is None else child.name
    os.mkdir(name, dir_fd=parent_fd)
    expected = entry_stat(child, parent_fd)
    try:
        with directory_handle(child, parent_fd, expected) as fd:
            return _visit(child, fd, parts[1:], operation, apply)
    except BaseException:
        try:
            if os.path.samestat(entry_stat(child, parent_fd), expected):
                os.rmdir(name, dir_fd=parent_fd)
        except (OSError, Skipped):
            pass  # Never remove replacement directories or other people's files.
        raise


def configure_adapter(client, repo, operation):
    root = _root(repo)
    relative = Path(PATHS[client])
    result = {"client": client, "repo": str(root), "path": str(root / relative), "operation": operation,
              "status": "not_installed", "would_change": False, "changed": False}

    def apply(before, path, parent_fd):
        remove = operation == "remove"
        owned, after = (_codex_plan(before, remove) if client == "codex" else
                        _plugin_plan(client, root, before, remove))
        if after is not None and len(after) > MAX_CONFIG:
            raise ValueError("Adapter replacement exceeds the size limit")
        differs = before != after
        if differs and operation in {"install", "remove"}:
            _write(path, parent_fd, before, after)
            result["changed"] = True
            owned = operation == "install"
        if owned:
            result.update(status="client_trust_pending", next="Review the project hook and reload the client; "
                          "client trust and invocation were not verified.")
        result["would_change"] = operation == "preview" and differs
        return result

    try:
        with ExitStack() as stack:
            fd = None
            for directory in (*reversed(root.parents), root):
                fd = stack.enter_context(directory_handle(directory, fd))
            return _visit(root, fd, relative.parts, operation, apply)
    except (ValueError, Skipped, OSError) as exc:
        reason = str(exc) if isinstance(exc, ValueError) else "Unsafe or unavailable project adapter path"
        return {**result, "status": "unknown", "reason": reason}
