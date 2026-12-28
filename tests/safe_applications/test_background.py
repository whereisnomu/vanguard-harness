import sys

import pytest

from vanguard.application_adapters import ApplicationActions, ApplicationRoute, CommandAction, LocalBrowserAction


def test_approved_background_command_is_literal_and_preferred():
    actions = ApplicationActions({"read": CommandAction((sys.executable, "-c", "print('ready')"))})
    assert actions.perform("read") == {"status": "complete", "code": 0, "output": "ready"}
    with pytest.raises(PermissionError):
        actions.perform("other")


def test_browser_requires_explicit_loopback_origin():
    with pytest.raises(ValueError):
        LocalBrowserAction("https://example.com", lambda origin: "unexpected")
    action = LocalBrowserAction("http://127.0.0.1:8123", lambda origin: origin)
    assert ApplicationActions({"inspect": action}).perform("inspect") == "http://127.0.0.1:8123"


def test_background_failure_does_not_repeat_action_in_browser():
    command = CommandAction((sys.executable, "-c", "raise SystemExit(2)"))
    browser = LocalBrowserAction("http://127.0.0.1:8123", lambda origin: pytest.fail("unexpected retry"))
    result = ApplicationActions({"change": ApplicationRoute(background=command, browser=browser)}).perform("change")
    assert result["status"] == "failed"
