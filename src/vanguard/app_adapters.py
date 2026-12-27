"""Narrow adapters for disposable application settings."""

from __future__ import annotations

import json
import os
from pathlib import Path

from .storage import write_bytes


class VSCodeSettingsAdapter:
    """Read and update only editor.tabSize in a run-owned VS Code profile."""

    name = "vscode-settings"
    version = "1"

    def __init__(self, run_root):
        supplied_root = Path(os.path.abspath(run_root))
        if any(self._is_link(path) for path in (supplied_root, *supplied_root.parents)):
            raise ValueError("run root cannot contain a symlink or junction")
        self.run_root = supplied_root.resolve(strict=True)
        if not self.run_root.is_dir():
            raise ValueError("run root must be a directory")

    @staticmethod
    def _is_link(path: Path) -> bool:
        return path.is_symlink() or path.is_junction()

    def _settings_path(self, target) -> Path:
        candidate = Path(target)
        if not candidate.is_absolute():
            candidate = self.run_root / candidate
        candidate = Path(os.path.abspath(candidate))
        expected = self.run_root / "User" / "settings.json"
        if candidate != expected:
            raise ValueError("target must be the run-root User/settings.json")
        if (self._is_link(self.run_root) or self._is_link(self.run_root / "User")
                or self._is_link(expected)):
            raise ValueError("settings path cannot contain a symlink or junction")
        if not (self.run_root / "User").is_dir() or not expected.is_file():
            raise ValueError("disposable settings file does not exist")
        return expected

    @staticmethod
    def _parse(raw: bytes) -> dict:
        try:
            text = raw.decode("utf-8")
            value = json.loads(text, object_pairs_hook=VSCodeSettingsAdapter._unique_object)
        except (UnicodeError, json.JSONDecodeError, ValueError):
            raise ValueError("settings must be JSON without comments or duplicate keys") from None
        if not isinstance(value, dict):
            raise ValueError("settings must be a JSON object")
        return value

    @staticmethod
    def _unique_object(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate JSON key")
            result[key] = value
        return result

    @staticmethod
    def _tab_size(value) -> int:
        if type(value) is not int or not 1 <= value <= 8:
            raise ValueError("editor.tabSize must be an integer from 1 through 8")
        return value

    def read(self, target) -> int:
        path = self._settings_path(target)
        settings = self._parse(path.read_bytes())
        if "editor.tabSize" not in settings:
            raise ValueError("editor.tabSize must be explicitly configured")
        return self._tab_size(settings["editor.tabSize"])

    def write(self, target, value, *, expected) -> None:
        value = self._tab_size(value)
        expected = self._tab_size(expected)
        path = self._settings_path(target)
        settings = self._parse(path.read_bytes())
        current = settings.get("editor.tabSize")
        if self._tab_size(current) != expected:
            raise RuntimeError("editor.tabSize changed before write")
        settings["editor.tabSize"] = value
        payload = (json.dumps(settings, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
                   + "\n").encode("utf-8")
        write_bytes(path, payload)