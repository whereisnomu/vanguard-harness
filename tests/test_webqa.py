import json
import subprocess
import sys

import pytest

from vanguard.webqa import _validate_results, validate_manifest, summarize, render_report


def manifest(**overrides):
    return {"version": 1, "origin": "http://127.0.0.1:8080", "path": "/",
            "viewports": [{"width": 320, "height": 720}], "steps": [], **overrides}


@pytest.mark.parametrize("origin", [
    "https://example.com", "http://localhost:8080", "http://127.0.0.1:8080@evil.test",
    "http://127.0.0.1:8080/", "http://127.0.0.1:0", "http://127.0.0.1:99999",
])
def test_origin_is_exact_loopback(origin):
    with pytest.raises(ValueError):
        validate_manifest(manifest(origin=origin))


def test_rejects_mutation_and_unknown_fields_without_opt_in():
    with pytest.raises(ValueError):
        validate_manifest(manifest(steps=[{"action": "click", "role": "button", "name": "Save"}]))
    with pytest.raises(ValueError):
        validate_manifest(manifest(unknown=True))
    with pytest.raises(ValueError):
        validate_manifest(manifest(path="//example.com"))


def test_explicit_interaction_and_bounded_steps():
    value = validate_manifest(manifest(allow_interactions=True, steps=[
        {"action": "press", "key": "Tab"},
        {"action": "focused", "role": "button", "name": "Save"},
    ]))
    assert value["allow_mutations"] is False
    with pytest.raises(ValueError):
        validate_manifest(manifest(allow_interactions=True, steps=[{"action": "press", "key": "Alt+F4"}]))
    with pytest.raises(ValueError):
        validate_manifest(manifest(steps=[{"action": "visible", "role": "heading", "name": "X"}] * 51))


def test_unknown_is_not_success_and_report_is_sanitized():
    checks = [{"width": 320, "height": 720, "checks": [{"id": "axe", "status": "unknown"}]}]
    assert summarize(checks)["unknown"] == 1
    report, code = render_report(checks, "json")
    assert code == 3
    assert json.loads(report)["summary"]["unknown"] == 1
    _, code = render_report([{"width": 320, "height": 720, "checks": [{"id": "fit", "status": "fail"}]}], "markdown")
    assert code == 1


def test_rejects_unexpected_runtime_data():
    value = validate_manifest(manifest())
    checks = [{"id": name, "status": "pass"} for name in ("navigation", "horizontal-fit", "axe", "network")]
    result = [{"width": 320, "height": 720, "checks": checks}]
    assert _validate_results(result, value) == result
    checks[0]["url"] = "private"
    with pytest.raises(ValueError):
        _validate_results(result, value)
    del checks[0]["url"]
    checks.pop()
    with pytest.raises(ValueError):
        _validate_results(result, value)


def test_cli_markdown_is_utf8_when_runtime_is_missing(tmp_path):
    source = tmp_path / "manifest.json"
    source.write_text(json.dumps(manifest()), encoding="utf-8")
    proc = subprocess.run(
        [sys.executable, "-m", "vanguard", "webqa", "run", str(source),
         "--runtime", str(tmp_path / "missing"), "--format", "markdown"],
        capture_output=True, encoding="utf-8", check=False,
    )
    assert proc.returncode == 3
    assert "Частичная проверка" in proc.stdout
    assert "runtime — unknown" in proc.stdout
