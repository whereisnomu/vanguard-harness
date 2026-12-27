"""Accessible form workflows through the public MCP tool."""
import os
from pathlib import Path

import pytest

pytest_plugins = ("test_fast_browser_origin",)

from test_fast_browser_mcp import NODE, browser_call, exchange, initialize, request  # noqa: E402
from test_fast_browser_origin import local_server, payload  # noqa: E402

pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js is needed for the MCP server")
FORM = Path(__file__).parent / "fixtures/fast-browser/registration.html"


def test_batch_rejects_excessive_waits_and_extra_actions():
    _, long_wait, zero_wait, too_many = exchange(
        initialize(),
        browser_call(2, [{"action": "wait", "text": "Ready", "timeoutMs": 5001}]),
        browser_call(3, [{"action": "wait", "text": "Ready", "timeoutMs": 0}]),
        browser_call(4, [{"action": "inspect"}] * 17),
    )
    assert all(response["error"]["code"] == -32602 for response in (long_wait, zero_wait, too_many))


@pytest.mark.skipif(os.environ.get("VANGUARD_TEST_HEADED_EDGE") != "1",
                    reason="Requires the pinned adapter, installed Edge and an interactive desktop")
def test_headed_form_batch_and_reuse(loopback_available, tmp_path):
    submitted = "/submitted?name=Ada&note=Hello&track=design&consent=on"
    pages = {
        "/": FORM.read_text(encoding="utf-8"),
        submitted: "<h1>Registration complete</h1>" + "".join(
            f"<p>Confirmation detail {index}</p>" for index in range(400)
        ),
    }
    profile_root = str(tmp_path.parent)
    env = {**os.environ, "TEMP": profile_root, "TMP": profile_root, "TMPDIR": profile_root}
    with local_server(pages=pages) as (origin, hits):
        steps = [
            {"action": "navigate", "url": origin},
            {"action": "inspect"},
            {"action": "fill", "label": "Full name (required)", "value": "Ada"},
            {"action": "fill", "placeholder": "Optional note", "value": "Hello"},
            {"action": "select", "label": "Track", "value": "design"},
            {"action": "check", "label": "I agree (required)"},
            {"action": "click", "role": "button", "name": "Submit registration"},
            {"action": "wait", "url": origin + submitted},
            {"action": "wait", "text": "Registration complete"},
        ]
        _, ambiguous, completed, reused, missing, timed_out = exchange(
            initialize(),
            browser_call(2, [steps[0], {"action": "click", "role": "button", "name": "Duplicate"},
                             {"action": "navigate", "url": origin + "/unexpected"}]),
            browser_call(3, steps),
            browser_call(4, [{"action": "screenshot"}]),
            browser_call(5, [steps[2], {"action": "navigate", "url": origin + "/unexpected"}]),
            browser_call(6, [{"action": "wait", "text": "Missing status", "timeoutMs": 50},
                             {"action": "navigate", "url": origin + "/unexpected"}]),
            env=env,
        )
    assert payload(ambiguous)["failedIndex"] == 1
    assert payload(missing)["failedIndex"] == 0
    assert payload(timed_out)["failedIndex"] == 0
    assert submitted in hits
    assert "/unexpected" not in hits
    result = payload(completed)
    assert [step["action"] for step in result["steps"]] == [step["action"] for step in steps]
    assert all(0 <= step["ms"] <= result["totalMs"] for step in result["steps"])
    assert "Registration" in result["steps"][1]["snapshot"]
    assert "Registration complete" in result["snapshot"]
    assert "<h1>" not in result["snapshot"]
    assert len(result["snapshot"]) == 8192
    assert result["snapshotTruncated"]
    assert len(completed["result"]["content"]) == 1
    assert "Registration complete" in payload(reused)["snapshot"]
    image = reused["result"]["content"][1]
    assert image["type"] == "image" and image["mimeType"] == "image/jpeg"
    assert 0 < len(image["data"]) <= 350000


def test_tool_discovery_advertises_accessible_form_operations():
    _, listing, invalid_format = exchange(
        initialize(), request(2, "tools/list"),
        browser_call(3, [{"action": "screenshot", "format": "gif"}]),
    )
    tool, = listing["result"]["tools"]
    variants = tool["inputSchema"]["properties"]["actions"]["items"]["oneOf"]
    actions = {step["properties"]["action"]["const"] for step in variants}
    assert actions == {
        "navigate", "inspect", "fill", "select", "check", "click", "wait", "screenshot",
        "keyboard", "viewport",
    }
    screenshot = next(step for step in variants if step["properties"]["action"]["const"] == "screenshot")
    assert screenshot["properties"]["format"]["enum"] == ["jpeg", "png"]
    keyboard = next(step for step in variants if step["properties"]["action"]["const"] == "keyboard")
    assert keyboard["properties"]["key"]["enum"]
    viewport = next(step for step in variants if step["properties"]["action"]["const"] == "viewport")
    assert viewport["properties"]["width"]["minimum"] > 0
    assert invalid_format["error"]["code"] == -32602
