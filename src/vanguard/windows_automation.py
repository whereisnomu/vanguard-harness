"""Explicitly granted Windows UI Automation actions on an identified window."""

from __future__ import annotations

import json
import os
import queue
import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class WindowTarget:
    hwnd: int
    pid: int
    created: str

    def __post_init__(self):
        if (type(self.hwnd) is not int or self.hwnd <= 0 or type(self.pid) is not int
                or self.pid <= 0 or not isinstance(self.created, str) or not self.created.isdigit()):
            raise ValueError("invalid window identity")


@dataclass(frozen=True)
class DesktopGrant:
    target: WindowTarget
    invoke_ids: frozenset[str]


# The script receives data on stdin. No request fields are evaluated as PowerShell.
_UIA = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
Add-Type @'
using System;
using System.Runtime.InteropServices;
public class VanguardWindow {
  [StructLayout(LayoutKind.Sequential)] public struct InputInfo { public uint size; public uint tick; }
  [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h, out uint p);
  [DllImport("user32.dll")] public static extern bool GetLastInputInfo(ref InputInfo i);
  [DllImport("kernel32.dll")] public static extern ulong GetTickCount64();
  public static bool Idle() {
    InputInfo i = new InputInfo(); i.size = (uint)Marshal.SizeOf(i);
    return GetLastInputInfo(ref i) && unchecked((uint)GetTickCount64() - i.tick) >= 600000;
  }
}
'@
$r = [Console]::ReadLine() | ConvertFrom-Json
$h = [IntPtr]([long]$r.hwnd)
[uint32]$owner = 0
if ([VanguardWindow]::GetWindowThreadProcessId($h, [ref]$owner) -eq 0 -or $owner -ne $r.pid) {
  throw 'window identity changed'
}
$created = (Get-Process -Id $owner).StartTime.ToUniversalTime().Ticks.ToString()
if ($r.mode -eq 'identify') {
  @{ created = $created } | ConvertTo-Json -Compress
  exit
}
if ($created -ne $r.created) { throw 'process identity changed' }
$root = [System.Windows.Automation.AutomationElement]::FromHandle($h)
$condition = New-Object System.Windows.Automation.PropertyCondition(
  [System.Windows.Automation.AutomationElement]::AutomationIdProperty, [string]$r.control)
$matches = $root.FindAll([System.Windows.Automation.TreeScope]::Descendants, $condition)
if ($matches.Count -ne 1 -or -not $matches[0].Current.IsEnabled) { throw 'control unavailable' }
$pattern = $matches[0].GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern)
if ($r.mode -eq 'inspect') { @{ status = 'available' } | ConvertTo-Json -Compress; exit }
[Console]::WriteLine('ready')
[Console]::Out.Flush()
if ([Console]::ReadLine() -ne 'allow') {
  @{ status = 'paused' } | ConvertTo-Json -Compress; exit
}
if (-not [VanguardWindow]::Idle()) { @{ status = 'paused' } | ConvertTo-Json -Compress; exit }
$pattern.Invoke()
@{ status = 'invoked' } | ConvertTo-Json -Compress
"""


def _powershell_command():
    if os.name != "nt":
        raise OSError("Windows UI Automation is unavailable")
    powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    return [str(powershell), "-NoProfile", "-NonInteractive", "-Command", _UIA]


def _windows_backend(mode, target, control=None):
    payload = {"mode": mode, "hwnd": target.hwnd, "pid": target.pid,
               "created": target.created, "control": control}
    result = subprocess.run(_powershell_command(),
                            input=(json.dumps(payload) + "\n").encode("ascii"), capture_output=True,
                            timeout=20, check=True, shell=False,
                            creationflags=subprocess.CREATE_NO_WINDOW)
    if len(result.stdout) > 1024:
        raise OSError("invalid UI Automation response")
    return json.loads(result.stdout)


def _windows_invoke(target, control, presence):
    payload = {"mode": "invoke", "hwnd": target.hwnd, "pid": target.pid,
               "created": target.created, "control": control}
    with subprocess.Popen(_powershell_command(), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, text=True, encoding="ascii",
                          creationflags=subprocess.CREATE_NO_WINDOW) as process:
        try:
            process.stdin.write(json.dumps(payload) + "\n")
            process.stdin.flush()
            ready = queue.Queue()
            reader = threading.Thread(target=lambda: ready.put(process.stdout.readline()), daemon=True)
            reader.start()
            try:
                message = ready.get(timeout=20)
            except queue.Empty:
                raise OSError("UI Automation readiness timed out") from None
            if message.strip() != "ready":
                raise OSError("UI Automation window or control unavailable")
            # The window and control have been resolved. Recheck all presence signals now.
            permission = "allow" if presence.desktop_available() else "pause"
            stdout, _ = process.communicate(permission + "\n", timeout=10)
            if process.returncode or len(stdout) > 1024:
                raise OSError("UI Automation did not confirm the action")
            return json.loads(stdout)
        except BaseException:
            process.kill()
            process.wait(timeout=5)
            raise


def identify_window(hwnd, pid):
    """Resolve the creation identity of an explicitly selected window."""
    placeholder = WindowTarget(hwnd, pid, "0")
    result = _windows_backend("identify", placeholder)
    return WindowTarget(hwnd, pid, result["created"])


class WindowsAutomation:
    def __init__(self, presence, grant, *, backend=None):
        self.presence = presence
        self.grant = grant
        self.backend = backend or (lambda target, control: _windows_invoke(target, control, self.presence))

    def _authorize(self, target, control):
        if (target != self.grant.target or not isinstance(control, str) or not control
                or control not in self.grant.invoke_ids):
            raise PermissionError("window or control is outside the desktop grant")

    def inspect(self, target, control):
        """Check the granted control without sending input or reading its contents."""
        self._authorize(target, control)
        return _windows_backend("inspect", target, control)

    def invoke(self, target, control):
        self._authorize(target, control)
        if not self.presence.desktop_available():
            return {"status": "paused"}
        try:
            result = self.backend(target, control)
            if result.get("status") == "paused":
                return {"status": "paused"}
            if result.get("status") != "invoked":
                return {"status": "unknown", "reconcile": True}
        except (OSError, ValueError, subprocess.SubprocessError):
            return {"status": "unknown", "reconcile": True}
        if not self.presence.desktop_available():
            return {"status": "paused", "reconcile": True}
        return {"status": "invoked"}
