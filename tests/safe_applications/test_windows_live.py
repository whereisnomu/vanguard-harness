"""Opt in with VANGUARD_TEST_WINDOWS_UIA=1. The test window is off the desktop."""

import os
import subprocess
from pathlib import Path

import pytest

from vanguard.user_presence import Presence, PresenceSignals
from vanguard.windows_automation import DesktopGrant, WindowsAutomation, identify_window


@pytest.mark.skipif(os.name != "nt" or os.getenv("VANGUARD_TEST_WINDOWS_UIA") != "1",
                    reason="requires an explicitly opted-in Windows UI Automation test")
def test_real_window_identity_and_control():
    powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    script = r"""
    $ErrorActionPreference = 'Stop'
    Add-Type -AssemblyName PresentationFramework
    Add-Type -AssemblyName WindowsBase
    $w = New-Object System.Windows.Window
    $w.Width = 200; $w.Height = 100; $w.Left = -10000; $w.Top = -10000
    $w.ShowActivated = $false; $w.ShowInTaskbar = $false
    $b = New-Object System.Windows.Controls.Button
    $b.Content = 'Save'
    [System.Windows.Automation.AutomationProperties]::SetAutomationId($b, 'save')
    $w.Content = $b
    $w.Add_SourceInitialized({
      $helper = New-Object System.Windows.Interop.WindowInteropHelper($w)
      [Console]::WriteLine(('{0},{1}' -f $helper.Handle.ToInt64(), $PID))
      [Console]::Out.Flush()
    })
    $w.ShowDialog() | Out-Null
    """
    process = subprocess.Popen([str(powershell), "-STA", "-NoProfile", "-NonInteractive",
                                "-Command", script], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               text=True, creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        line = process.stdout.readline()
        assert line, process.stderr.read()
        hwnd, pid = map(int, line.strip().split(","))
        target = identify_window(hwnd, pid)
        # Inspection is read-only. The deliberately unavailable presence signal prevents input.
        automation = WindowsAutomation(Presence(lambda: PresenceSignals(None, None, None, None)),
                                       DesktopGrant(target, frozenset({"save"})))
        assert automation.inspect(target, "save") == {"status": "available"}
        assert automation.invoke(target, "save") == {"status": "paused"}
        # Exercise the real UIA handshake while withholding permission before invocation.
        samples = iter([PresenceSignals(600, False, False, False), PresenceSignals(0, None, None, None)])
        automation = WindowsAutomation(Presence(lambda: next(samples)), DesktopGrant(target, frozenset({"save"})))
        assert automation.invoke(target, "save") == {"status": "paused"}
    finally:
        process.terminate()
        process.wait(timeout=10)
