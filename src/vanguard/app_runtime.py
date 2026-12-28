"""Manage a disposable web application bound to an owned loopback port."""

import ctypes
import ctypes.wintypes
import json
import os
import re
import socket
import subprocess
import time
import uuid
from pathlib import Path
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener

from .artifacts import ArtifactCollector
from .outcomes import OutcomeStore
from .redact import redact


class AppRuntimeError(RuntimeError):
    """The disposable application could not be started or safely stopped."""


class AppRuntime:
    """Launch an argv-only app and wait for its fixed ``/`` readiness route."""

    MAX_READINESS_SECONDS = 15
    HOST = "127.0.0.1"
    _http = build_opener(ProxyHandler({}))

    @staticmethod
    def vscode_ui_gate(run_root, *, observation=None):
        """Return pass only for a matching controller observation with a checked PNG artifact."""
        if observation is None:
            return {
                "status": "blocked-live",
                "verdict": "blocked",
                "reason": "controller UI observation is required",
            }
        if not isinstance(observation, dict):
            return {
                "status": "blocked-live",
                "verdict": "blocked",
                "reason": "controller UI observation is incomplete",
            }
        expected = observation.get("expected_tab_size")
        observed = observation.get("effective_tab_size")
        phase = observation.get("phase")
        status_text = observation.get("status_bar_text")
        title = observation.get("window_title")
        expected_phase_value = {"apply": 4, "rollback": 2}.get(phase) if isinstance(phase, str) else None
        if (observation.get("observed") is not True or observation.get("source") != "controller-cua"
                or type(expected) is not int or expected not in range(1, 9)
                or expected_phase_value != expected or type(observed) is not int or observed != expected
                or not isinstance(status_text, str)
                or not re.fullmatch(r"(?:Spaces|Пробелы):\s*[1-8]", status_text)
                or int(re.search(r"[1-8]", status_text).group()) != expected
                or not isinstance(title, str) or "test.txt" not in title.lower()):
            return {
                "status": "blocked-live",
                "verdict": "blocked",
                "reason": "controller UI observation does not match the expected VS Code state",
            }
        pointer = observation.get("artifact")
        try:
            from .artifacts import ArtifactCollector

            checked = ArtifactCollector(run_root).validate(pointer)
            if checked.get("media_type") != "image/png":
                raise ValueError("controller UI evidence must be a PNG")
            path = Path(run_root) / Path(*checked["path"].split("/"))
            with path.open("rb") as stream:
                if stream.read(8) != b"\x89PNG\r\n\x1a\n":
                    raise ValueError("controller UI evidence is not a PNG image")
        except (OSError, TypeError, ValueError, KeyError):
            return {
                "status": "blocked-live",
                "verdict": "blocked",
                "reason": "controller UI screenshot evidence is missing or invalid",
            }
        return {"status": "observed", "verdict": "pass", "observation": {
            "phase": phase, "expected_tab_size": expected, "effective_tab_size": observed,
            "status_bar_text": status_text, "window_title": title,
            "artifact": checked,
        }}

    @staticmethod
    def verify_browser(run_root, run_id, directory, observer, *, binding, command_ok,
                       worker_verdict=None, secrets=()):
        """Invoke a controller-owned probe afresh. Never consume a worker's pass as proof."""
        observation = None
        if observer is not None and command_ok:
            try:
                observation = observer(directory, **{**binding, "revision": dict(binding["revision"])})
            except (OSError, AppRuntimeError, subprocess.SubprocessError):
                pass
        verdict, observed = OutcomeStore.browser_verdict(observation, binding)
        if not command_ok:
            verdict, observed = "fail", "Required controller command failed"
        elif worker_verdict is not None and worker_verdict != verdict and verdict == "pass":
            verdict, observed = "fail", "Worker verdict contradicts controller observation"
        observed = redact(observed, secrets)
        safe = {**binding, "expected": redact(binding["expected"], secrets),
                "observed": observed, "verdict": verdict}
        return AppRuntime.record_ui_evidence(
            run_root, run_id, **safe,
            artifacts=[(f"browser-{uuid.uuid4().hex}.json", "application/json",
                        json.dumps({**safe, "run_id": run_id}, sort_keys=True).encode())],
        )

    @staticmethod
    def record_ui_evidence(run_root, run_id, *, task_id, attempt, criterion_id, revision,
                           verdict, expected, observed, artifacts):
        """Bind explicitly supplied controller UI evidence to a checked outcome.

        ``artifacts`` is a bounded list of ``(name, media_type, bytes)`` tuples
        collected by the controller (for example browser screenshot and DOM
        observation). Browser navigation never writes paths directly. The shared
        stores enforce safe artifact paths, size/digest checks, and exact revision
        binding before a controller verdict is persisted.
        """
        if not isinstance(artifacts, (list, tuple)) or len(artifacts) > 8:
            raise ValueError("UI evidence must contain at most 8 explicit artifacts")
        collector = ArtifactCollector(run_root)
        pointers = []
        for name, media_type, data in artifacts:
            if media_type.startswith("text/") or media_type == "application/json":
                data = redact(data.decode("utf-8")).encode("utf-8")
            pointers.append(collector.collect(
                data, name=name, media_type=media_type, collector="controller-ui",
            ))
        return OutcomeStore(run_root, run_id).record(
            task_id=task_id, attempt=attempt, criterion_id=criterion_id,
            revision=revision, verdict=verdict, observer="controller",
            expected=expected, observed=observed, artifacts=pointers,
        )

    @staticmethod
    def _process_identity(process):
        if os.name == "nt":
            creation = ctypes.wintypes.FILETIME()
            exit_time = ctypes.wintypes.FILETIME()
            kernel = ctypes.wintypes.FILETIME()
            user = ctypes.wintypes.FILETIME()
            if not ctypes.windll.kernel32.GetProcessTimes(
                    process._handle, ctypes.byref(creation), ctypes.byref(exit_time),
                    ctypes.byref(kernel), ctypes.byref(user)):
                raise AppRuntimeError("unable to capture owned process identity")
            return (process.pid, creation.dwHighDateTime, creation.dwLowDateTime)
        from .process import process_identity
        created = process_identity(process.pid)
        if created is None:
            raise AppRuntimeError("unable to capture owned process identity")
        return (process.pid, created)

    def __init__(self, argv, *, cwd, timeout=MAX_READINESS_SECONDS, env=None):
        if (not isinstance(argv, (list, tuple)) or not argv
                or any(not isinstance(argument, str) or not argument for argument in argv)):
            raise ValueError("argv must be a non-empty sequence of strings")
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not 0 < timeout <= 15:
            raise ValueError("readiness timeout must be greater than zero and at most 15 seconds")
        self.argv = tuple(argv)
        self.cwd = os.fspath(cwd)
        self.timeout = float(timeout)
        self.env = dict(env) if env is not None else None
        self.process = None
        self.pid = None
        self.pid_identity = None
        self.origin = None
        self.readiness_status = None

    def start(self):
        if self.process is not None:
            raise AppRuntimeError("runtime has already been started")
        # Binding port zero asks the OS for an unused port. Close before launch so
        # servers that cannot inherit this socket can bind it; bind failures block.
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as reservation:
            reservation.bind((self.HOST, 0))
            port = reservation.getsockname()[1]
        command = [part.replace("{host}", self.HOST).replace("{port}", str(port))
                   for part in self.argv]
        flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
        try:
            process = subprocess.Popen(command, cwd=self.cwd, env=self.env, shell=False,
                                        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                        stderr=subprocess.DEVNULL, creationflags=flags,
                                        start_new_session=os.name != "nt")
        except OSError as error:
            raise AppRuntimeError(f"application startup failed: {error}") from error
        self.process = process
        self.pid = process.pid
        # The Popen object is the OS process handle/ownership token. Keep its
        # identity alongside the PID so no later PID lookup is used for shutdown.
        try:
            self.pid_identity = self._process_identity(process)
        except AppRuntimeError:
            self._cleanup()
            raise
        self.origin = f"http://{self.HOST}:{port}"
        deadline = time.monotonic() + self.timeout
        while time.monotonic() < deadline:
            if process.poll() is not None:
                self._cleanup()
                raise AppRuntimeError("application startup failed before readiness (possible port conflict)")
            try:
                with self._http.open(
                        self.origin + "/", timeout=min(0.25, max(0.01, deadline - time.monotonic()))) as response:
                    self.readiness_status = response.status
                if 200 <= self.readiness_status < 400:
                    return self
            except (OSError, URLError):
                pass
            time.sleep(min(0.05, max(0, deadline - time.monotonic())))
        self._cleanup()
        raise AppRuntimeError(f"application readiness timed out after {self.timeout:g} seconds")

    def _cleanup(self):
        process = self.process
        if process is not None and process.poll() is None:
            process.kill()
            process.wait(timeout=5)

    def stop(self):
        """Stop only the exact Popen process owned by this runtime instance."""
        if self.process is None or self.process.poll() is not None:
            return
        if self.pid_identity != self._process_identity(self.process):
            raise AppRuntimeError("owned process identity mismatch; refusing shutdown")
        self._cleanup()
