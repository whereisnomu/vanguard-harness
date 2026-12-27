"""Install optional project-local goal hooks for supported clients."""

import json
import os
import shlex
from contextlib import ExitStack
from pathlib import Path

from . import auto_context
from .code_search import Skipped, directory_handle
from .prompt_context import _root

PATHS = {"codex": ".codex/hooks.json", "opencode": ".opencode/plugins/vanguard-goal/index.ts",
         "pi": ".pi/extensions/vanguard-goal.ts"}
MODULE = "vanguard.goal_hook"
LABEL = "Saving Vanguard goal"

_JS = r"""
function selected(directory: unknown): directory is string {
  if (typeof directory !== "string" || !isAbsolute(directory)) return false;
  const rel = relative(REPO, directory);
  return rel === "" || (!rel.startsWith("..") && !isAbsolute(rel));
}

function saveGoal(prompt: string, cwd: string, session?: string, turn?: string): Promise<string> {
  return new Promise((resolve) => {
    const child = execFile(PYTHON, ["-I", "-B", "-m", "vanguard.goal_hook",
      "--client", CLIENT, "--repo", REPO, "--store", STORE], {
      cwd: REPO, shell: false, windowsHide: true, timeout: 5000, maxBuffer: 8192, encoding: "utf8",
    }, (error, stdout) => {
      if (error) return resolve("Vanguard could not save the goal. Use vanguard_goal_start before routing.");
      try {
        const result = JSON.parse(stdout);
        resolve(typeof result.instruction === "string" ? result.instruction :
          "Vanguard could not save the goal. Use vanguard_goal_start before routing.");
      } catch {
        resolve("Vanguard could not save the goal. Use vanguard_goal_start before routing.");
      }
    });
    child.stdin?.on("error", () => {});
    child.stdin?.end(JSON.stringify({ prompt, cwd, session_id: session, turn_id: turn }));
  });
}
"""

_PI = r"""
export default function vanguardGoal(pi: ExtensionAPI) {
  pi.on("before_agent_start", async (event, ctx) => {
    if (event.messageType !== "user" || !selected(ctx.cwd) || !event.prompt?.trim()) return;
    const instruction = await saveGoal(event.prompt, ctx.cwd);
    return { message: { customType: "vanguard-goal", content: instruction, display: false } };
  });
}
"""

_OPENCODE = r"""
export default Plugin.define({
  id: "vanguard-goal",
  async setup(ctx) {
    await ctx.session.hook("prompt", async (event) => {
      if (!selected(ctx.location.directory) || typeof event.prompt?.text !== "string" ||
          !event.prompt.text.trim()) return;
      const e = event as any;
      const instruction = await saveGoal(event.prompt.text, ctx.location.directory, e.sessionID, e.messageID);
      // The admission hook persists rewritten text. Keep the original request intact above the marker.
      event.prompt.text += "\n\n[Vanguard routing context] " + instruction +
        " Use only the text before this marker as the original request.";
    });
  },
});
"""


def _arguments(client, root, store):
    return [auto_context._python(), "-I", "-B", "-m", MODULE, "--client", client,
            "--repo", str(root), "--store", str(store)]


def _codex_group(root, store):
    argv = _arguments("codex", root, store)
    if os.name == "nt":
        if any(any(c in arg for c in '%!"\r\n') for arg in argv):
            raise ValueError("Unsupported path for a Codex command hook")
        command = (f'"{argv[0]}" -I -B -m {MODULE} --client codex '
                   f'--repo "{root}" --store "{store}"')
    else:
        command = shlex.join(argv)
    return {"hooks": [{"type": "command", "command": command, "timeout": 6, "statusMessage": LABEL}]}


def _plugin_plan(client, root, store, before, remove):
    imported = ('import { Plugin } from "@opencode/plugin";' if client == "opencode" else
                'import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";')
    expected = (
        "// Managed by Vanguard auto-goal v1. Review before trusting.\n"
        f"{imported}\n"
        'import { execFile } from "node:child_process";\n'
        'import { isAbsolute, relative } from "node:path";\n'
        f"const REPO = {json.dumps(str(root))};\nconst STORE = {json.dumps(str(store))};\n"
        f"const PYTHON = {json.dumps(auto_context._python())};\nconst CLIENT = {json.dumps(client)};\n"
        + _JS + (_OPENCODE if client == "opencode" else _PI)
    ).encode("utf-8")
    if before is not None and before != expected:
        raise ValueError("An unrelated or modified adapter file was preserved")
    return before is not None, None if remove else expected


def configure_adapter(client, repo, store, operation):
    if operation not in {"preview", "install", "status", "remove"}:
        raise ValueError("Unknown adapter operation")
    root = _root(repo)
    store = Path(store).resolve()
    relative = Path(PATHS[client])
    result = {"client": client, "repo": str(root), "path": str(root / relative), "operation": operation,
              "status": "not_installed", "would_change": False, "changed": False}

    def apply(before, path, parent_fd):
        remove = operation == "remove"
        if client == "codex":
            owned, after = auto_context._codex_plan(before, remove, expected=_codex_group(root, store),
                                                    module=MODULE, label=LABEL)
        else:
            owned, after = _plugin_plan(client, root, store, before, remove)
        if after is not None and len(after) > auto_context.MAX_CONFIG:
            raise ValueError("Adapter replacement exceeds the size limit")
        differs = before != after
        if differs and operation in {"install", "remove"}:
            auto_context._write(path, parent_fd, before, after)
            result["changed"] = True
            owned = not remove
        if owned:
            result.update(status="client_trust_pending", next="Review the hook and reload the client. "
                          "Client trust and invocation were not verified.")
        result["would_change"] = operation == "preview" and differs
        return result

    try:
        with ExitStack() as stack:
            fd = None
            for directory in (*reversed(root.parents), root):
                fd = stack.enter_context(directory_handle(directory, fd))
            return auto_context._visit(root, fd, relative.parts, operation, apply)
    except (ValueError, Skipped, OSError) as exc:
        reason = str(exc) if isinstance(exc, ValueError) else "Unsafe or unavailable project adapter path"
        return {**result, "status": "unknown", "reason": reason}
