"""Run explicitly configured background actions before browser or desktop actions."""

from __future__ import annotations

import ipaddress
import os
import subprocess
from dataclasses import dataclass
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from .redact import redact, secrets_from_environ


def _origin(url):
    parsed = urlsplit(url)
    try:
        host = "127.0.0.1" if parsed.hostname == "localhost" else parsed.hostname
        address = ipaddress.ip_address(host)
        port = parsed.port
    except (ValueError, TypeError):
        raise ValueError("action requires a loopback HTTP origin") from None
    if (parsed.scheme not in ("http", "https") or not address.is_loopback or parsed.username
            or parsed.password or parsed.query or parsed.fragment or parsed.path not in ("", "/")):
        raise ValueError("action requires a loopback HTTP origin")
    host = f"[{address}]" if address.version == 6 else str(address)
    return f"{parsed.scheme}://{host}" + (f":{port}" if port is not None else "")


def _timeout(value):
    if type(value) not in (int, float) or not 0 < value <= 60:
        raise ValueError("action timeout must be between zero and 60 seconds")


@dataclass(frozen=True)
class CommandAction:
    argv: tuple[str, ...]
    timeout: float = 15

    def __post_init__(self):
        if (not self.argv or not all(isinstance(s, str) and s for s in self.argv)
                or not os.path.isabs(self.argv[0])):
            raise ValueError("command must use an explicit absolute executable")
        _timeout(self.timeout)

    def run(self, *, cwd=None, env=None):
        result = subprocess.run(self.argv, cwd=cwd, env=env, capture_output=True, timeout=self.timeout, shell=False)
        return {"status": "complete" if result.returncode == 0 else "failed",
                "code": result.returncode, "output": redact(
                    result.stdout[:4096].decode("utf-8", "replace"), secrets_from_environ()).strip()}


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


@dataclass(frozen=True)
class LocalApiAction:
    origin: str
    path: str
    method: str = "GET"
    body: bytes | None = None
    timeout: float = 15

    def __post_init__(self):
        object.__setattr__(self, "origin", _origin(self.origin))
        if (not isinstance(self.path, str) or not self.path.startswith("/") or self.path.startswith("//")
                or any(c in self.path for c in ("\\", "#", "\r", "\n"))
                or self.method not in ("GET", "POST", "PUT", "PATCH", "DELETE")
                or (self.body is not None and not isinstance(self.body, bytes))):
            raise ValueError("invalid local API action")
        _timeout(self.timeout)

    def run(self):
        request = Request(self.origin + self.path, data=self.body, method=self.method)
        opener = build_opener(ProxyHandler({}), _NoRedirect())
        try:
            response = opener.open(request, timeout=self.timeout)
        except HTTPError as error:
            response = error
        with response:
            return {"status": "complete" if 200 <= response.status < 300 else "failed",
                    "code": response.status,
                    "output": redact(response.read(4096).decode("utf-8", "replace"),
                                     secrets_from_environ()).strip()}


@dataclass(frozen=True)
class LocalBrowserAction:
    origin: str
    browser: object

    def __post_init__(self):
        object.__setattr__(self, "origin", _origin(self.origin))
        if not callable(self.browser):
            raise ValueError("an explicitly enabled browser adapter is required")

    def run(self):
        return self.browser(self.origin)


@dataclass(frozen=True)
class DesktopAction:
    automation: object
    target: object
    control: str

    def run(self):
        return self.automation.invoke(self.target, self.control)


@dataclass(frozen=True)
class ApplicationRoute:
    background: CommandAction | LocalApiAction | None = None
    browser: LocalBrowserAction | None = None
    desktop: DesktopAction | None = None

    def select_kind(self):
        if (self.background is not None and not isinstance(self.background, (CommandAction, LocalApiAction))
                or self.browser is not None and not isinstance(self.browser, LocalBrowserAction)
                or self.desktop is not None and not isinstance(self.desktop, DesktopAction)):
            raise ValueError("invalid application route")
        for kind in ("background", "browser", "desktop"):
            if getattr(self, kind) is not None:
                return kind
        raise ValueError("application route has no approved action")

    def select(self):
        return getattr(self, self.select_kind())


class ApplicationActions:
    """Only registered action names can run. A failed action is never retried elsewhere."""

    def __init__(self, actions):
        self._actions = {name: action.select() if isinstance(action, ApplicationRoute) else action
                         for name, action in actions.items()}
        if any(not isinstance(action, (CommandAction, LocalApiAction, LocalBrowserAction, DesktopAction))
               for action in self._actions.values()):
            raise ValueError("unsupported application action")

    def perform(self, name):
        if name not in self._actions:
            raise PermissionError("application action is not granted")
        return self._actions[name].run()
