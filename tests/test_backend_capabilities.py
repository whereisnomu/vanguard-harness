from vanguard import capabilities


def test_hermes_file_and_terminal_do_not_imply_browser():
    report = capabilities.capability_report(
        {"backend": "hermes", "executable": "hermes", "home": "/private"})

    assert report["version"] == 1
    assert report["capabilities"]["files"]["status"] == "available"
    assert report["capabilities"]["terminal"]["status"] == "available"
    assert report["capabilities"]["local_browser"]["status"] == "unavailable"


def test_installation_auth_and_live_readiness_are_separate_and_unknown():
    report = capabilities.capability_report(
        {"backend": "codex", "executable": "codex", "api_key": "secret"})

    assert report["installation"]["status"] == "unknown"
    assert report["authentication"]["status"] == "unknown"
    assert report["live_readiness"]["status"] == "unknown"


def test_browser_is_reported_only_when_effective_route_enables_it():
    report = capabilities.capability_report({"backend": "codex", "model": "browser-capable-name"},
                                            local_browser=True)

    assert report["capabilities"]["local_browser"]["status"] == "available"
    assert report["capabilities"]["local_browser"]["evidence"] == "effective-route"


def test_unknown_backend_stays_unknown_and_report_excludes_secrets_and_endpoints():
    report = capabilities.capability_report(
        {"backend": "future", "endpoint": "https://private.example", "token": "secret"})
    serialized = repr(report)

    assert all(value["status"] == "unknown" for value in report["capabilities"].values())
    assert "secret" not in serialized
    assert "private.example" not in serialized
