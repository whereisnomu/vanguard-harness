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
