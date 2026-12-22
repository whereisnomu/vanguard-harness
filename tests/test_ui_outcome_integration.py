from vanguard.app_runtime import AppRuntime
from vanguard.capabilities import capability_report
from vanguard.outcomes import OutcomeStore

REVISION = {"head": "a" * 40, "index_sha256": "b" * 64, "files_sha256": "c" * 64}


def test_ui_evidence_collector_is_available():
    assert hasattr(AppRuntime, "record_ui_evidence"), "managed app evidence needs an outcome binding boundary"


def test_managed_ui_artifacts_are_bound_to_controller_outcome_and_revision(tmp_path):
    outcome = AppRuntime.record_ui_evidence(
        tmp_path, "run-1", task_id="ui-check", attempt=1, criterion_id="settings-saved",
        revision=REVISION, verdict="pass", expected="Theme remains dark after restart",
        observed="Theme persisted as dark", artifacts=[
            ("settings.png", "image/png", b"png evidence"),
            ("observation.json", "application/json", b'{"theme":"dark"}'),
        ],
    )

    assert outcome["observer"] == "controller"
    assert outcome["verdict"] == "pass"
    assert [item["media_type"] for item in outcome["artifacts"]] == ["image/png", "application/json"]
    assert all(item["revision"] == REVISION for item in outcome["artifacts"])
    assert OutcomeStore(tmp_path, "run-1").read("ui-check", 1)["outcomes"] == [outcome]


def test_luna_file_terminal_route_does_not_claim_browser_capability():
    report = capability_report({"backend": "local", "model": "Luna"})
    assert report["capabilities"]["files"]["status"] == "available"
    assert report["capabilities"]["terminal"]["status"] == "available"
    assert report["capabilities"]["local_browser"]["status"] == "unavailable"
