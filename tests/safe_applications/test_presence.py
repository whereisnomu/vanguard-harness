import pytest

from vanguard.user_presence import Presence, PresenceSignals, WindowsActivityProbe


@pytest.mark.parametrize("signals", [
    PresenceSignals(599, False, False, False),
    PresenceSignals(600, True, False, False),
    PresenceSignals(600, False, True, False),
    PresenceSignals(600, False, False, True),
    PresenceSignals(600, None, False, False),
    PresenceSignals(None, False, False, False),
])
def test_desktop_input_requires_all_signals_clear(signals):
    assert not Presence(lambda: signals).desktop_available()


def test_presence_is_sampled_again_before_each_action():
    samples = iter([PresenceSignals(600, False, False, False),
                    PresenceSignals(0, False, False, False)])
    presence = Presence(lambda: next(samples))
    assert presence.desktop_available()
    assert not presence.desktop_available()


def test_process_probe_treats_unknown_applications_as_uncertain():
    probe = WindowsActivityProbe()
    assert probe.classify(["explorer.exe"]) == (False, False, False)
    assert probe.classify(["explorer.exe", "unknown.exe"]) == (None, None, None)
    assert probe.classify(["zoom.exe", "unknown.exe"]) == (None, None, True)
    assert probe.classify(["steam.exe"]) == (False, True, False)
