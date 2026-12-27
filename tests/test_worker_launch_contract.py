import json
from xml.etree import ElementTree as ET

import pytest

from vanguard import agents


FULL_SPEC = (
    "\n  Quoted title: \"Spécification complète\"\r\n"
    + "  Preserve this multiline requirement verbatim.\r\n" * 100
    + "\nEND-OF-CONTROLLER-SPEC-8DE19C\t \r\n"
)


@pytest.fixture(params=["codex", "hermes"])
def external_worker(request, tmp_path, monkeypatch):
    calls = []

    def run(argv, cwd, timeout, env=None, input_text=None):
        calls.append((argv, cwd, input_text))
        if argv[1:2] == ["config"]:
            # Keep Hermes' real preflight in the path so invalid specs must reject even before it.
            output = json.dumps({"provider": "openai-codex", "context_length": 64000})
        else:
            output = "fixture completed"
        return {"code": 0, "output": output, "seconds": 0}

    monkeypatch.setattr(agents, "run", run)
    directory = tmp_path / "project with spaces"
    directory.mkdir()
    run_dir = tmp_path / "run"
    (run_dir / "evidence").mkdir(parents=True)
    if request.param == "codex":
        worker = agents.CodexWorker("codex-fixture")
    else:
        worker = agents.HermesWorker("hermes-fixture", tmp_path, provider="openai-codex")
    return worker, directory, run_dir, calls, request.param


@pytest.fixture
def checks_task():
    return {"id": "launch-contract", "prompt": "Verify one slice", "paths": [], "checks": [
        ["{python}", "-m", "pytest", "tests/test with spaces.py", "-k", "one or two"],
        ["tool with spaces", "--literal", 'a "quoted" value', ""],
    ]}


def test_external_worker_delivers_verbatim_spec_on_stdin(external_worker, checks_task):
    worker, directory, run_dir, calls, backend = external_worker
    worker(checks_task, directory, {"run_dir": run_dir, "spec": FULL_SPEC})

    (argv, cwd, stdin), = [call for call in calls if call[2] is not None]
    assert cwd == directory
    if backend == "codex":
        assert argv[:2] == ["codex-fixture", "exec"]
        assert argv[-1] == "-"
    else:
        assert argv[:4] == ["hermes-fixture", "chat", "--query-file", "-"]
        assert argv[argv.index("--in") + 1] == str(directory)
    assert len(FULL_SPEC) > 4000
    if backend == "codex":
        xml = stdin[stdin.index("<vanguard_context "):stdin.index("</vanguard_context>") + len("</vanguard_context>")]
        delivered = ET.fromstring(xml).findtext("specification")
    else:
        _, _, spec_section = stdin.partition("\n\nFull controller specification:\n")
        delivered, _, _ = spec_section.partition("\nEnd of controller specification.")
    assert delivered == FULL_SPEC
    assert "read_context" not in stdin


def test_external_worker_delivers_exact_resolved_check_argv(external_worker, checks_task, monkeypatch):
    worker, directory, run_dir, calls, backend = external_worker
    python = str(directory / "Python install" / "python.exe")
    monkeypatch.setattr(agents, "python_executable", lambda: python)
    worker(checks_task, directory, {"run_dir": run_dir, "spec": "Valid controller spec"})

    (stdin,) = [stdin for _, _, stdin in calls if stdin is not None]
    if backend == "codex":
        xml = stdin[stdin.index("<vanguard_context "):stdin.index("</vanguard_context>") + len("</vanguard_context>")]
        resolved = [[arg.text or "" for arg in command] for command in ET.fromstring(xml).find("controller_checks")]
    else:
        _, marker, following = stdin.partition("with these resolved argv arrays: ")
        assert marker, "stdin did not identify the resolved acceptance checks"
        resolved, _ = json.JSONDecoder().raw_decode(following)
    assert resolved == [
        [python, "-m", "pytest", "tests/test with spaces.py", "-k", "one or two"],
        ["tool with spaces", "--literal", 'a "quoted" value', ""],
    ]


@pytest.mark.parametrize("spec_context", [
    pytest.param({}, id="missing"),
    pytest.param({"spec": ""}, id="empty"),
    pytest.param({"spec": " \t\r\n"}, id="blank"),
    pytest.param({"spec": ["not a spec string"]}, id="non-string"),
])
def test_external_worker_rejects_invalid_spec_before_any_launch(external_worker, checks_task, spec_context):
    worker, directory, run_dir, calls, _ = external_worker
    with pytest.raises(ValueError, match="spec"):
        worker(checks_task, directory, {"run_dir": run_dir, **spec_context})
    assert calls == []


def test_local_worker_reads_spec_using_its_actual_context_tool(tmp_path):
    class FixtureClient:
        model = "offline fixture"

        def complete(self, messages, tools):
            if messages[-1]["role"] != "tool":
                assert "read_context(document='spec')" in messages[-1]["content"]
                assert "END-OF-CONTROLLER-SPEC-8DE19C" not in messages[-1]["content"]
                assert any(tool["function"]["name"] == "read_context" for tool in tools)
                return {"tool_calls": [{"id": "spec-read", "function": {
                    "name": "read_context", "arguments": json.dumps({"document": "spec", "line_count": 120}),
                }}]}, {}
            assert messages[-1]["tool_call_id"] == "spec-read"
            assert json.loads(messages[-1]["content"])["content"] == FULL_SPEC.replace("\r\n", "\n")
            return {"content": "fixture read the spec"}, {}

    directory = tmp_path / "project with spaces"
    directory.mkdir()
    task = {"id": "local-spec", "prompt": "Read the controller spec", "paths": [], "checks": []}
    result = agents.LocalWorker(FixtureClient(), context_tokens=32768)(
        task, directory, {"run_dir": tmp_path / "run", "spec": FULL_SPEC},
    )
    assert result["summary"] == "fixture read the spec"
    assert result["tool_calls"] == 1
