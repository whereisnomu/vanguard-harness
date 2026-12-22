import json

import pytest

from vanguard import agents
from vanguard.contracts import ContractError


# Synthetic session identifier of the shape minted by the Hermes text CLI.
TRAILER = "session_id: 20000101_000000_abcdef"
# Synthetic identifier matching the reported gateway format.
GATEWAY_ID = "local-" + "0123456789abcdef" * 4
GATEWAY_TRAILER = f"session_id: {GATEWAY_ID}"
PLAN = {
    "version": 1,
    "name": "Fixture plan",
    "spec": "Verify one observable behavior",
    "goal": {
        "objective": "Verify Hermes plan parsing",
        "success_criteria": ["The planner returns a validated plan"],
        "status": "active",
        "next_action": "first-slice",
        "source": "planner",
    },
    "tasks": [{
        "id": "first-slice",
        "title": "First slice",
        "prompt": "Check the planner",
        "classification": {"intent": "implement", "domain": "software", "rationale": "Check the planner",
                           "confidence": 1, "tools": [], "unavailable": []},
        "paths": ["tests/test_hermes_planning.py"],
        "checks": [["{python}", "-m", "pytest"]],
    }],
    "integration_checks": [["{python}", "-m", "pytest"]],
}
PLAN_JSON = json.dumps(PLAN, indent=2)


@pytest.fixture
def hermes_plan(monkeypatch, tmp_path):
    calls = []
    environments = []
    client = agents.HermesClient("hermes.exe", tmp_path / "home", tmp_path,
                                 model="fixture-model", provider="openai-codex")

    def make(output, code=0):
        def subprocess_result(argv, cwd, timeout, env=None, input_text=None):
            if argv[1:] == ["config", "get", "model", "--json"]:
                return {"code": 0, "output": json.dumps({
                    "provider": "openai-codex", "default": "fixture-model", "context_length": 64000,
                })}
            assert argv[1] == "chat"
            calls.append(argv)
            environments.append(env)
            return {"code": code, "output": output}

        monkeypatch.setattr(agents, "run", subprocess_result)
        return agents.make_plan(client, "Make a fixture plan")

    make.environments = environments
    return make, calls


def test_hermes_planner_has_explicit_turn_budget(hermes_plan):
    make, calls = hermes_plan
    assert make(PLAN_JSON) == PLAN
    argv, = calls
    assert argv.count("--max-turns") == 1
    budget = argv.index("--max-turns")
    assert argv[budget + 1] == "4"


def test_hermes_planner_selects_explicit_empty_toolset(hermes_plan):
    make, calls = hermes_plan
    assert make(PLAN_JSON) == PLAN
    argv, = calls
    toolsets = argv.index("--toolsets")
    assert argv[toolsets + 1] == "bot_room"


def test_hermes_planner_clears_kanban_worker_marker(hermes_plan, monkeypatch):
    make, _ = hermes_plan
    monkeypatch.setenv("HERMES_KANBAN_TASK", "inherited-worker-task")

    assert make(PLAN_JSON) == PLAN
    assert make.environments[-1]["HERMES_KANBAN_TASK"] == ""


@pytest.mark.parametrize("output", [
    " \t\n" + PLAN_JSON + "\r\n ",
    PLAN_JSON + "\n\n" + TRAILER + "\n",
    PLAN_JSON.replace("\n", "\r\n") + "\r\n\r\n" + TRAILER + "\r\n\r\n",
    PLAN_JSON + "\n" + GATEWAY_TRAILER + "\n",
], ids=["bare", "lf-trailer", "crlf-trailer", "gateway-trailer"])
def test_hermes_planner_accepts_valid_plan(hermes_plan, output):
    make, _ = hermes_plan
    try:
        plan = make(output)
    except json.JSONDecodeError as error:
        raise AssertionError(f"Valid Hermes plan was rejected: {error}") from error
    assert plan == PLAN


@pytest.mark.parametrize(("output", "error"), [
    pytest.param(PLAN_JSON[:-1], json.JSONDecodeError, id="malformed-json"),
    pytest.param(json.dumps(dict(PLAN, version=2)), ContractError, id="invalid-plan-shape"),
    pytest.param("[" + PLAN_JSON + "]", ValueError, id="non-object"),
    pytest.param(PLAN_JSON[:-1] + ', "extra": NaN}', ValueError, id="non-json-number"),
    pytest.param("Status message\n" + PLAN_JSON, json.JSONDecodeError, id="leading-prose"),
    pytest.param(PLAN_JSON + "\nStatus message", json.JSONDecodeError, id="trailing-prose"),
    pytest.param("```json\n" + PLAN_JSON + "\n```", json.JSONDecodeError, id="markdown-fence"),
    pytest.param(PLAN_JSON + "\n{}\n" + TRAILER, json.JSONDecodeError, id="second-json-value"),
    pytest.param(PLAN_JSON + "\n" + TRAILER.replace("abcdef", "abcdeG"),
                 json.JSONDecodeError, id="invalid-session-id"),
    pytest.param(PLAN_JSON + f"\nsession_id: {GATEWAY_ID[:-1]}",
                 json.JSONDecodeError, id="short-gateway-id"),
    pytest.param(PLAN_JSON + f"\nsession_id: {GATEWAY_ID[:-1]}F",
                 json.JSONDecodeError, id="uppercase-gateway-id"),
    pytest.param(PLAN_JSON + "\n" + GATEWAY_TRAILER + "-extra",
                 json.JSONDecodeError, id="gateway-id-with-suffix"),
    pytest.param(PLAN_JSON + "\n" + TRAILER.replace(": ", ":  "),
                 json.JSONDecodeError, id="malformed-trailer-spacing"),
    pytest.param(PLAN_JSON + " " + TRAILER, json.JSONDecodeError, id="inline-trailer"),
    pytest.param(PLAN_JSON + "\n" + TRAILER + "\n" + TRAILER, json.JSONDecodeError, id="duplicate-trailers"),
    pytest.param(PLAN_JSON + "\n" + TRAILER + "\nWarning", json.JSONDecodeError, id="non-final-trailer"),
])
def test_hermes_planner_rejects_invalid_output(hermes_plan, output, error):
    make, _ = hermes_plan
    with pytest.raises(error):
        make(output)


@pytest.mark.parametrize(("code", "output"), [
    (1, PLAN_JSON),
    (75, PLAN_JSON + "\n" + TRAILER + "\n"),
    (124, "not JSON"),
])
def test_hermes_planner_rejects_nonzero_before_parsing(hermes_plan, code, output):
    make, _ = hermes_plan
    with pytest.raises(RuntimeError, match=rf"Hermes planner exited with code {code};"):
        make(output, code)


def test_hermes_planner_nonzero_error_includes_redacted_diagnostic(hermes_plan):
    make, _ = hermes_plan
    output = ("Authentication failed with status 401\n"
              "Authorization: Bearer bearer-secret-value\n"
              "api_key=API_SECRET_MARKER\n"
              "access_token=oauth-secret-value\n"
              "https://user:PASSWORD_SECRET_MARKER@auth.example/callback?code=device-secret-value\n")

    with pytest.raises(RuntimeError) as raised:
        make(output, 1)

    message = str(raised.value)
    assert "Authentication failed with status 401" in message
    assert "[REDACTED]" in message
    assert "bearer-secret-value" not in message
    assert "API_SECRET_MARKER" not in message
    assert "oauth-secret-value" not in message
    assert "PASSWORD_SECRET_MARKER" not in message
    assert "device-secret-value" not in message


def test_hermes_planner_redacts_compact_jwts_and_authorization_codes(hermes_plan):
    make, _ = hermes_plan
    jwt = ("eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9."
           "eyJzdWIiOiJ1c2VyIn0.c2lnbmF0dXJl")
    output = (
        f"session token={jwt}\n"
        "authorization_code=AUTHORIZATION_CODE_SECRET\n"
        "https://auth.example/callback?auth_code=AUTH_CODE_SECRET"
        "&authorization_code=OAUTH_CODE_SECRET\n"
        "https://auth.example/callback#access_token=FRAGMENT_TOKEN_SECRET\n"
    )

    with pytest.raises(RuntimeError) as raised:
        make(output, 1)

    message = str(raised.value)
    assert "[REDACTED]" in message
    assert jwt not in message
    assert "AUTHORIZATION_CODE_SECRET" not in message
    assert "AUTH_CODE_SECRET" not in message
    assert "OAUTH_CODE_SECRET" not in message
    assert "FRAGMENT_TOKEN_SECRET" not in message


def test_hermes_planner_redacts_supported_session_id_formats(hermes_plan):
    make, _ = hermes_plan
    legacy_id = "20000101_000000_abcdef"
    gateway_id = "local-" + "0123456789abcdef" * 4

    with pytest.raises(RuntimeError) as raised:
        make(f"session_id: {legacy_id}\nsession_id: {gateway_id}\n", 1)

    message = str(raised.value)
    assert legacy_id not in message
    assert gateway_id not in message


def test_hermes_planner_redacts_quoted_and_prefixed_secrets_and_basic_auth(hermes_plan):
    make, _ = hermes_plan
    output = (
        '{"api_key": "SHORT_API_KEY_SECRET"}\n'
        "OPENAI_API_KEY=OPENAI_SHORT_SECRET\n"
        "Authorization: Basic dXNlcjpwYXNzd29yZA==\n"
        '{"password":"pre\\"ESCAPED_JSON_SECRET"}\n'
        r'{\"api_key\": \"ESCAPED_JSON_KEY_SECRET\"}' "\n"
    )

    with pytest.raises(RuntimeError) as raised:
        make(output, 1)

    message = str(raised.value)
    assert "SHORT_API_KEY_SECRET" not in message
    assert "OPENAI_SHORT_SECRET" not in message
    assert "dXNlcjpwYXNzd29yZA==" not in message
    assert "ESCAPED_JSON_SECRET" not in message
    assert "ESCAPED_JSON_KEY_SECRET" not in message
    assert "Authorization: [REDACTED]" in message


def test_hermes_planner_redacts_multiply_escaped_json_field(hermes_plan):
    make, _ = hermes_plan
    secret = "MULTI_ESCAPED_JSON_KEY_SECRET"

    with pytest.raises(RuntimeError) as raised:
        make(r'{\\\"api_key\\\": \\\"MULTI_ESCAPED_JSON_KEY_SECRET\\\", '
             r'\\\"session_id\\\": \\\"20000101_000000_abcdef\\\", '
             r'\\\"error\\\": \\\"invalid scope\\\"}'
             "\nretained diagnostic context", 1)

    message = str(raised.value)
    assert secret not in message
    assert "20000101_000000_abcdef" not in message
    assert "invalid scope" in message
    assert "retained diagnostic context" in message


def test_hermes_planner_redacts_unquoted_token_and_preserves_same_line_suffix(hermes_plan):
    make, _ = hermes_plan
    session_id = "20000101_000000_abcdef"

    with pytest.raises(RuntimeError) as raised:
        make(f"session_id: {session_id}; HTTP 401: redirect failed", 1)

    message = str(raised.value)
    assert session_id not in message
    assert "HTTP 401: redirect failed" in message


def test_hermes_planner_preserves_suffix_after_quoted_query_value(hermes_plan):
    make, _ = hermes_plan
    session_id = "20000101_000000_abcdef"

    with pytest.raises(RuntimeError) as raised:
        make(f'session_id="{session_id}"&status=401; HTTP 401: redirect failed', 1)

    message = str(raised.value)
    assert session_id not in message
    assert "&status=401; HTTP 401: redirect failed" in message


def test_hermes_planner_does_not_trust_redaction_marker_in_secret_value(hermes_plan):
    make, _ = hermes_plan
    secret = "ACTUAL_TOKEN_AFTER_MARKER_SECRET"

    with pytest.raises(RuntimeError) as raised:
        make(f"api_key=[REDACTED]{secret}\nHTTP 401: invalid credentials", 1)

    message = str(raised.value)
    assert secret not in message
    assert "HTTP 401: invalid credentials" in message


def test_hermes_planner_redacts_multiline_quoted_secret_and_keeps_context(hermes_plan):
    make, _ = hermes_plan
    secret = "MULTILINE_PASSWORD_SECRET"
    suffix_secret = "MULTILINE_SUFFIX_API_SECRET"

    with pytest.raises(RuntimeError) as raised:
        make(f'password="first line\ncontinued {secret}"; HTTP 401: redirect failed; '
             f"api_key={suffix_secret}\n"
             "retained diagnostic context", 1)

    message = str(raised.value)
    assert secret not in message
    assert suffix_secret not in message
    assert "HTTP 401: redirect failed" in message
    assert "retained diagnostic context" in message


def test_hermes_planner_fails_closed_after_empty_secret_field(hermes_plan):
    make, _ = hermes_plan
    secret = "MULTILINE_UNQUOTED_API_KEY_SECRET"

    with pytest.raises(RuntimeError) as raised:
        make(f"HTTP 401: invalid credentials\napi_key:\n  {secret}\n", 1)

    message = str(raised.value)
    assert secret not in message
    assert "HTTP 401: invalid credentials" in message
    assert "[remaining diagnostic omitted]" in message


def test_hermes_planner_normalizes_unicode_line_separators_before_redaction(hermes_plan):
    make, _ = hermes_plan
    secret = "UNICODE_SEPARATOR_API_KEY_SECRET"

    with pytest.raises(RuntimeError) as raised:
        make(f"HTTP 401: invalid credentials\u2028api_key:\u2029  {secret}\u2028", 1)

    message = str(raised.value)
    assert secret not in message
    assert "HTTP 401: invalid credentials" in message
    assert "[remaining diagnostic omitted]" in message


def test_hermes_planner_removes_terminal_controls_before_secret_redaction(hermes_plan):
    make, _ = hermes_plan

    with pytest.raises(RuntimeError) as raised:
        make("api_key\x7f=CONTROL_BYPASS_SECRET\n"
             "api_key\x9b31m=C1_CSI_BYPASS_SECRET\n"
             "first\rsecond\x7fthird\x85fourth", 1)

    message = str(raised.value)
    assert "CONTROL_BYPASS_SECRET" not in message
    assert "C1_CSI_BYPASS_SECRET" not in message
    assert "firstsecondthirdfourth" in message
    assert "\r" not in message
    assert "\x7f" not in message
    assert "\x85" not in message


def test_hermes_planner_nonzero_diagnostic_is_bounded(hermes_plan):
    make, _ = hermes_plan
    output = "beginning marker\n" + "safe diagnostic line\n" * 1000 + "final cause marker"

    with pytest.raises(RuntimeError) as raised:
        make(output, 1)

    message = str(raised.value)
    assert "[earlier output omitted]" in message
    assert "beginning marker" not in message
    assert "final cause marker" in message
    assert len(message) <= 1400


def test_hermes_planner_redacts_before_bounding_excerpt(hermes_plan):
    make, _ = hermes_plan
    secret = "STRADDLING_SECRET_MARKER_" + "x" * 1800

    with pytest.raises(RuntimeError) as raised:
        make("api_key=" + secret + "\n" + "tail context\n" * 100, 1)

    message = str(raised.value)
    assert "tail context" in message
    assert "STRADDLING_SECRET_MARKER" not in message
    assert "x" * 80 not in message


def test_hermes_planner_nonzero_empty_output_keeps_generic_error(hermes_plan):
    make, _ = hermes_plan

    with pytest.raises(RuntimeError, match=r"Hermes planner exited with code 1;") as raised:
        make("  \r\n\t  ", 1)

    assert "no terminal output captured" in str(raised.value)
