"""Explicit local controller adapters. No adapter is enabled by default."""

import hashlib
import json
import os
import subprocess
from pathlib import Path

from .action_recovery import ActionRecoveryStore, RecoveryBlocked
from .app_transactions import _file_lock, _thread_lock_for
from .application_adapters import (ApplicationRoute, CommandAction, DesktopAction, LocalApiAction,
                                   LocalBrowserAction)
from .auxiliary_routing import AuxiliaryRouter, Route
from .process import local_environment
from .redact import redact, secrets_from_environ
from .user_presence import Presence, WindowsPresence
from .windows_automation import DesktopGrant, WindowTarget, WindowsAutomation


def _argv(value):
    if (not isinstance(value, (list, tuple)) or not value
            or not all(isinstance(s, str) and s for s in value) or not os.path.isabs(value[0])):
        raise ValueError("adapter argv must start with an absolute executable")
    return tuple(value)


def _exchange(argv, request, *, cwd=None, timeout=15):
    if type(timeout) not in (int, float) or not 0 < timeout <= 60:
        raise ValueError("invalid adapter timeout")
    try:
        result = subprocess.run(argv, input=json.dumps(request).encode(), cwd=cwd,
                                capture_output=True, timeout=timeout, shell=False, env=local_environment())
    except subprocess.TimeoutExpired:
        raise TimeoutError("local adapter timed out") from None
    if result.returncode or len(result.stdout) > 65536:
        raise ValueError("local adapter failed or returned oversized output")
    value = json.loads(result.stdout)
    if not isinstance(value, dict):
        raise ValueError("local adapter must return a JSON object")
    return value


class ConfiguredRuntime:
    """Build adapters from trusted client configuration, never from a worker plan."""

    def __init__(self, settings=None, *, project=None):
        settings = {} if settings is None else settings
        if not isinstance(settings, dict) or set(settings) - {"project", "browser", "actions", "tasks", "auxiliary"}:
            raise ValueError("invalid runtime adapter settings")
        if not isinstance(settings.get("actions", {}), dict):
            raise ValueError("runtime actions must be a mapping")
        if settings.get("actions") or settings.get("tasks"):
            selected = settings.get("project")
            if (not project or not isinstance(selected, str) or not Path(selected).is_absolute()
                    or Path(selected).resolve() != Path(project).resolve()):
                raise ValueError("application actions require an explicit matching project")
        self.fingerprint = hashlib.sha256(json.dumps(settings, sort_keys=True).encode()).hexdigest()
        self.browser = None
        if "browser" in settings:
            browser = settings["browser"]
            self.browser = (_argv(browser["argv"]), browser.get("timeout", 15))
        self.actions = {}
        self.readbacks = {}
        routes = {}
        for name, spec in settings.get("actions", {}).items():
            kind = spec.get("kind")
            if kind == "route":
                routes[name] = spec
                continue
            if kind == "command":
                action = CommandAction(_argv(spec["argv"]), spec.get("timeout", 15))
            elif kind == "api":
                body = spec.get("body")
                action = LocalApiAction(spec["origin"], spec["path"], spec.get("method", "GET"),
                                        body.encode() if isinstance(body, str) else None,
                                        spec.get("timeout", 15))
            elif kind == "desktop":
                target = WindowTarget(**spec["target"])
                control = spec["control"]
                grant = DesktopGrant(target, frozenset([control]))
                presence = Presence(WindowsPresence(spec.get("activity_argv")),
                                    idle_seconds=spec.get("idle_seconds", 600))
                action = DesktopAction(WindowsAutomation(presence, grant), target, control)
            elif kind == "browser":
                argv, timeout = _argv(spec["argv"]), spec.get("timeout", 15)

                def open_browser(origin, argv=argv, timeout=timeout):
                    response = _exchange(argv, {"operation": "open", "origin": origin}, timeout=timeout)
                    if response.get("origin") != origin or response.get("status") != "invoked":
                        raise RecoveryBlocked("Browser action did not confirm invocation")
                    return {"status": "invoked"}

                action = LocalBrowserAction(spec["origin"], open_browser)
            else:
                raise ValueError("unsupported configured application action")
            self.actions[name] = action
            if "readback_argv" in spec:
                self.readbacks[name] = (_argv(spec["readback_argv"]), spec.get("timeout", 15))
        for name, spec in routes.items():
            choices = {}
            for kind in ("background", "browser", "desktop"):
                if kind in spec:
                    ref = spec[kind]
                    if ref not in self.actions:
                        raise ValueError("application route must reference a registered action")
                    choices[kind] = self.actions[ref]
            self.actions[name] = ApplicationRoute(**choices).select()
            selected = next(spec[kind] for kind in ("background", "browser", "desktop") if kind in choices)
            if selected in self.readbacks:
                self.readbacks[name] = self.readbacks[selected]
        if any(isinstance(action, (DesktopAction, LocalBrowserAction)) and name not in self.readbacks
               for name, action in self.actions.items()):
            raise ValueError("browser and desktop actions require independent read-back")
        self.tasks = settings.get("tasks", {})
        if (not isinstance(self.tasks, dict) or any(
                not isinstance(names, list) or not all(isinstance(n, str) and n in self.actions for n in names)
                or len(set(names)) != len(names) for names in self.tasks.values())):
            raise ValueError("task action grants must name distinct registered actions")
        self.router = None
        if "auxiliary" in settings:
            auxiliary = settings["auxiliary"]
            if not project or not auxiliary.get("measurement_reference"):
                raise ValueError("auxiliary routing requires project and measurement reference")

            def route(spec):
                argv, timeout = _argv(spec["argv"]), spec.get("timeout", 15)

                def classify(text):
                    return _exchange(argv, {"kind": "classify", "text": text}, timeout=timeout).get("value")

                def search(text, rows):
                    return _exchange(argv, {"kind": "search", "text": text, "rows": rows},
                                     timeout=timeout).get("value")

                return Route(spec["name"], spec["version"], spec["boundary"], classify, search)

            self.router = AuxiliaryRouter(project, route(auxiliary["baseline"]), route(auxiliary["candidate"]))
            self.router.qualify(auxiliary.get("cases"), auxiliary.get("measurements"))

    def observe_browser(self, directory, **binding):
        if self.browser is None:
            return None
        argv, timeout = self.browser
        # The probe receives the identity of the observation, never its expected answer.
        request = {key: value for key, value in binding.items() if key != "expected"}
        try:
            result = _exchange(argv, request, cwd=directory, timeout=timeout)
            if any(result.get(key) != value for key, value in request.items()):
                return None
            observed = result.get("observed")
            if not isinstance(observed, str) or not observed.strip():
                return None
            return {**binding, "observed": redact(observed, secrets_from_environ())[:1000], "verdict": "pass"}
        except (OSError, ValueError, subprocess.SubprocessError):
            return None

    def run_actions(self, directory, journal, task_id, revision, *, before_action=lambda: None):
        """Run each granted action at most once. Uncertain effects require inspection."""
        for name in self.tasks.get(task_id, []):
            store = ActionRecoveryStore(journal, f"{task_id}:{name}")
            lock_path = store.path.with_suffix(".execution")
            with _thread_lock_for(lock_path), _file_lock(lock_path):
                data = store.read()
                def observe(action):
                    if name not in self.readbacks or not store.matches_intent(action, {"name": name}):
                        raise RecoveryBlocked("Application action requires independent read-back")
                    argv, timeout = self.readbacks[name]
                    before_action()
                    binding = {"task_id": task_id, "name": name, "action_id": action["id"],
                               "revision": revision}
                    try:
                        result = _exchange(argv, binding, cwd=directory, timeout=timeout)
                    except (OSError, ValueError, subprocess.SubprocessError):
                        return {"status": "unknown"}
                    if any(result.get(key) != value for key, value in binding.items()):
                        return {"status": "unknown"}
                    return {key: result[key] for key in ("status", "result") if key in result}

                if data["pending"]:
                    observed = store.reconcile(revision, observe)
                    if observed["status"] == "unknown":
                        raise RecoveryBlocked("Application action read-back remains unknown")
                    data = store.read()
                if data["history"]:
                    last = data["history"][-1]
                    if last["revision"] != revision or last["status"] not in ("confirmed", "applied", "not_applied"):
                        raise RecoveryBlocked("Application action was already run on a different revision")
                    if last["status"] != "not_applied":
                        continue
                before_action()
                action_id = store.begin(phase="application", revision=revision, intent={"name": name},
                                        budget={}, completed=[])
                action = self.actions[name]
                try:
                    result = (action.run(cwd=directory, env=local_environment())
                              if isinstance(action, CommandAction) else action.run())
                    if result.get("status") not in ("complete", "invoked"):
                        raise RecoveryBlocked("Application action did not confirm its outcome")
                except (OSError, ValueError, subprocess.SubprocessError):
                    raise RecoveryBlocked("Application action outcome is unknown; inspect before retrying") from None
                if isinstance(action, (DesktopAction, LocalBrowserAction)):
                    observed = store.reconcile(revision, observe)
                    if observed["status"] != "applied":
                        raise RecoveryBlocked("Application action has no confirmed result")
                else:
                    store.finish(action_id, result)
