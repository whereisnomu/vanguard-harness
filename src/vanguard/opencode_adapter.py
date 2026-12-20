"""Use an explicitly selected OpenCode provider/model through its installed CLI."""

import json
import os
import re

from .process import run


def _model(value):
    if (not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,94}", value)
            or "/" not in value or not all(value.split("/", 1))):
        raise ValueError("Set an OpenCode model as provider/model")
    return value


def _text(result):
    if result.get("code") or result.get("cancelled"):
        raise RuntimeError("OpenCode exited unsuccessfully; check the selected provider and CLI")
    parts = []
    for line in result.get("output", "").splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        if event.get("type") == "error":
            raise RuntimeError("OpenCode reported a provider or execution error")
        if event.get("type") == "text":
            part = event.get("part")
            if isinstance(part, dict) and isinstance(part.get("text"), str):
                parts.append(part["text"])
    if not parts:
        raise RuntimeError("OpenCode returned no final text; check CLI output and provider")
    return "".join(parts).strip()


def _environment(model):
    # OpenCode can use a separate small model for titles. Pin it as well.
    try:
        config = json.loads(os.environ.get("OPENCODE_CONFIG_CONTENT") or "{}")
        if not isinstance(config, dict):
            raise ValueError
    except ValueError:
        raise ValueError("OPENCODE_CONFIG_CONTENT must be a JSON object") from None
    config["small_model"] = model
    return {"OPENCODE_CONFIG_CONTENT": json.dumps(config)}


def _executable(value):
    if value != "opencode":
        return value
    from .client_setup import resolve_opencode

    discovery = resolve_opencode()
    if not discovery.path:
        raise ValueError(discovery.message)
    return discovery.path


class OpenCodeClient:
    def __init__(self, executable, cwd, model, timeout=300):
        self.executable, self.cwd = str(executable), str(cwd)
        self.model, self.timeout = _model(model), timeout

    def complete(self, messages, tools=None):
        if tools:
            raise ValueError("OpenCode planning does not expose API tool schemas")
        prompt = "\n\n".join(message.get("content", "") for message in messages)
        prompt += "\nReturn only the requested JSON. Do not edit files or invoke other orchestrators."
        result = run([_executable(self.executable), "run", "--format", "json", "--agent", "plan",
                      "--model", self.model], self.cwd, self.timeout, input_text=prompt,
                     env={**_environment(self.model), "OPENCODE_PERMISSION": json.dumps({"*": "deny"})})
        return {"role": "assistant", "content": _text(result)}, {}


class OpenCodeWorker:
    def __init__(self, executable="opencode", model=None, timeout=900):
        self.executable, self.model, self.timeout = str(executable), _model(model), timeout

    def __call__(self, task, directory, context):
        from .agents import messages_for, worker_environment

        prompt = "\n\n".join(message["content"] for message in messages_for(task, directory, context,
                                                                                backend="opencode"))
        prompt += "\nDo not commit, push, or invoke another orchestrator. Stay in the assigned paths."
        if context.get("verification_feedback"):
            prompt += "\nController verification feedback:\n" + json.dumps(context["verification_feedback"])
        cancellation = {"cancel": context["process_cancel"]} if context.get("process_cancel") else {}
        result = run([_executable(self.executable), "run", "--format", "json", "--agent", "build",
                      "--model", self.model], directory, self.timeout, input_text=prompt,
                     env={**(worker_environment(task, context, directory) or {}),
                          **_environment(self.model)}, **cancellation)
        return {"summary": _text(result)[-6000:], "backend": "opencode",
                "model": self.model, "seconds": result.get("seconds")}
