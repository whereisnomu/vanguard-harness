import pytest

from vanguard.user_presence import Presence, PresenceSignals
from vanguard.windows_automation import DesktopGrant, WindowTarget, WindowsAutomation


TARGET = WindowTarget(hwnd=123, pid=456, created="123456")


def test_action_rechecks_presence_and_grant():
    samples = iter([PresenceSignals(600, False, False, False),
                    PresenceSignals(600, False, False, False),
                    PresenceSignals(0, False, False, False)])
    calls = []
    grant = DesktopGrant(TARGET, frozenset({"save"}))
    automation = WindowsAutomation(Presence(lambda: next(samples)), grant,
                                   backend=lambda *args: calls.append(args) or {"status": "invoked"})
    assert automation.invoke(TARGET, "save")["status"] == "invoked"
    assert automation.invoke(TARGET, "save")["status"] == "paused"
    assert len(calls) == 1
    with pytest.raises(PermissionError):
        automation.invoke(TARGET, "delete")


def test_unknown_effect_requires_reconciliation():
    def failed(*args):
        raise OSError("connection lost")

    automation = WindowsAutomation(Presence(lambda: PresenceSignals(600, False, False, False)),
                                   DesktopGrant(TARGET, frozenset({"save"})), backend=failed)
    assert automation.invoke(TARGET, "save") == {"status": "unknown", "reconcile": True}


def test_user_return_after_save_pauses_without_repeating():
    samples = iter([PresenceSignals(600, False, False, False), PresenceSignals(0, False, False, False)])
    saved = []
    automation = WindowsAutomation(
        Presence(lambda: next(samples)), DesktopGrant(TARGET, frozenset({"save"})),
        backend=lambda *args: saved.append("saved") or {"status": "invoked"},
    )
    assert automation.invoke(TARGET, "save") == {"status": "paused", "reconcile": True}
    assert saved == ["saved"]
