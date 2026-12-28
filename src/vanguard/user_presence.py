"""Conservative, fresh presence checks for operations on the primary desktop."""

from __future__ import annotations

import ctypes
import csv
import io
import json
import math
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

from .process import local_environment


@dataclass(frozen=True)
class PresenceSignals:
    idle_seconds: float | None
    video: bool | None
    game: bool | None
    call: bool | None


class Presence:
    def __init__(self, sample, *, idle_seconds=600):
        if type(idle_seconds) not in (int, float) or not math.isfinite(idle_seconds) or idle_seconds < 600:
            raise ValueError("desktop idle threshold must be at least 600 seconds")
        self.sample = sample
        self.idle_seconds = idle_seconds

    def desktop_available(self):
        try:
            signals = self.sample()
            idle = signals.idle_seconds
            return (type(idle) in (int, float) and math.isfinite(idle) and idle >= self.idle_seconds
                    and signals.video is False and signals.game is False and signals.call is False)
        except (AttributeError, OSError, ValueError, subprocess.SubprocessError):
            return False


def windows_idle_seconds():
    """Read the input clock without collecting keys or pointer positions."""
    if os.name != "nt":
        return None

    class LastInputInfo(ctypes.Structure):
        _fields_ = [("size", ctypes.c_uint32), ("tick", ctypes.c_uint32)]

    info = LastInputInfo(ctypes.sizeof(LastInputInfo), 0)
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
        return None
    tick = ctypes.windll.kernel32.GetTickCount64
    tick.restype = ctypes.c_uint64
    return ((tick() - info.tick) & 0xFFFFFFFF) / 1000


class WindowsActivityProbe:
    """Conservatively classify running applications without recording their names.

    Browsers and media players count as possible video playback. Unknown
    processes prevent a clear signal. A local installation can supply additional
    reviewed background process names or use a more precise activity probe.
    """

    SAFE = frozenset({"system", "system idle process", "explorer.exe", "svchost.exe",
                      "services.exe", "lsass.exe", "wininit.exe", "csrss.exe", "smss.exe",
                      "winlogon.exe", "dwm.exe", "sihost.exe", "taskhostw.exe",
                      "searchindexer.exe", "runtimebroker.exe", "fontdrvhost.exe"})
    VIDEO = frozenset({"chrome.exe", "msedge.exe", "firefox.exe", "vlc.exe",
                       "wmplayer.exe", "mpv.exe", "moviesandtv.exe"})
    GAME = frozenset({"steam.exe", "steamwebhelper.exe", "epicgameslauncher.exe",
                      "xboxgamebar.exe", "battle.net.exe"})
    CALL = frozenset({"zoom.exe", "teams.exe", "ms-teams.exe", "skype.exe", "discord.exe"})

    def __init__(self, *, safe_processes=()):
        self.safe = self.SAFE | frozenset(name.casefold() for name in safe_processes)

    def classify(self, processes):
        names = {name.casefold() for name in processes if name}
        if not names:
            return None, None, None
        unknown = names - self.safe - self.VIDEO - self.GAME - self.CALL
        return tuple(True if names & category else None if unknown else False
                     for category in (self.VIDEO, self.GAME, self.CALL))

    def __call__(self):
        if os.name != "nt":
            return None, None, None
        try:
            executable = Path(os.environ["SystemRoot"]) / "System32/tasklist.exe"
            result = subprocess.run([str(executable), "/FO", "CSV", "/NH"], capture_output=True,
                                    timeout=2, check=True, creationflags=subprocess.CREATE_NO_WINDOW)
            rows = csv.reader(io.StringIO(result.stdout.decode("oem", "replace")))
            return self.classify(row[0] for row in rows if row)
        except (KeyError, OSError, ValueError, subprocess.SubprocessError):
            return None, None, None


class WindowsPresence:
    """Combine the Windows input clock with an explicitly configured local activity probe.

    The probe must return JSON booleans for video, game and call. Missing, invalid,
    unavailable or timed-out probes leave desktop input disabled.
    """

    def __init__(self, activity_argv=None):
        if activity_argv is not None and (
            not isinstance(activity_argv, (tuple, list)) or not activity_argv
            or not all(isinstance(s, str) and s for s in activity_argv)
            or not os.path.isabs(activity_argv[0])
        ):
            raise ValueError("activity probe must be an explicit absolute executable argv")
        self.activity_argv = activity_argv
        self.default_probe = WindowsActivityProbe()

    def __call__(self):
        idle = windows_idle_seconds()
        unknown = PresenceSignals(idle, None, None, None)
        if idle is None:
            return unknown
        if not self.activity_argv:
            return PresenceSignals(idle, *self.default_probe())
        try:
            result = subprocess.run(self.activity_argv, capture_output=True, timeout=2, check=True,
                                    shell=False, env=local_environment())
            if len(result.stdout) > 1024:
                return unknown
            data = json.loads(result.stdout)
            if not isinstance(data, dict):
                return unknown
            flags = [data.get(key) if type(data.get(key)) is bool else None
                     for key in ("video", "game", "call")]
            return PresenceSignals(idle, *flags)
        except (OSError, ValueError, subprocess.SubprocessError):
            return unknown
