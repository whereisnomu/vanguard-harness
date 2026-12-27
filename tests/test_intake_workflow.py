import hashlib
import json
import tomllib

import pytest

from vanguard.cli import worker_for
from vanguard.codex_routing import install_routing


def test_routing_formalizes_before_selecting_a_workflow(tmp_path):
    install_routing(tmp_path)
    text = (tmp_path / "AGENTS.md").read_text(encoding="utf-8")
    assert "Formalize every new request first" in text
    assert text.index("Formalize every new request first") < text.index("For simple questions")
    assert "vanguard_formalize" in text
    assert "status and resume" in text


def test_context_policy_preserves_other_config_and_is_idempotent(tmp_path):
    from vanguard.codex_routing import install_context_policy
    config = tmp_path / "config.toml"
    config.write_text('model = "example"\n[features]\nexample = true\n', encoding="utf-8")
    install_context_policy(tmp_path)
    first = config.read_bytes()
    parsed = tomllib.loads(first.decode())
    assert parsed["model_auto_compact_token_limit"] == 120000
    assert parsed["features"]["example"] is True
    install_context_policy(tmp_path)
    assert config.read_bytes() == first


def test_context_policy_keeps_stricter_existing_limit(tmp_path):
    from vanguard.codex_routing import install_context_policy
    config = tmp_path / "config.toml"
    config.write_text("model_auto_compact_token_limit = 80000\n", encoding="utf-8")
    install_context_policy(tmp_path)
    assert tomllib.loads(config.read_text())["model_auto_compact_token_limit"] == 80000


def test_context_policy_limits_existing_total_window(tmp_path):
    from vanguard.codex_routing import install_context_policy

    config = tmp_path / "config.toml"
    config.write_text('model_auto_compact_token_limit = 200000 # keep comment\n'
                      'model_auto_compact_token_limit_scope = "body_after_prefix"\n', encoding="utf-8")
    install_context_policy(tmp_path)
    parsed = tomllib.loads(config.read_text(encoding="utf-8"))
    assert parsed["model_auto_compact_token_limit"] == 120000
    assert parsed["model_auto_compact_token_limit_scope"] == "total"
    assert "# keep comment" in config.read_text(encoding="utf-8")


def test_local_worker_context_is_capped_but_can_be_smaller(tmp_path):
    from vanguard.intake_workflow import context_limit
    assert context_limit(200000) == 120000
    assert context_limit(32000) == 32000
    with pytest.raises(ValueError):
        context_limit(0)
    assert worker_for({"backend": "local"}, {}, tmp_path, context_tokens=200000).context_tokens == 120000


def test_context_discovery_keeps_unknown_and_smaller_windows(monkeypatch, tmp_path):
    from vanguard.agents import ChatClient

    client = worker_for({"backend": "local"}, {}, tmp_path).client
    for discovered, expected in ((None, None), (32000, 32000), (200000, 120000)):
        monkeypatch.setattr(ChatClient, "loaded_context", lambda self, **kwargs: discovered)
        assert client.loaded_context() == expected


def test_formalization_exposes_software_stages_before_planning():
    from vanguard.requirements_formalizer import formalize

    result = formalize("Add a greeting file")
    assert result["workflow"][0]["id"] == "formalize"
    assert result["workflow"][1] == {
        "id": "grill-with-docs", "skills": ["domain-modeling", "grilling"]
    }


def test_workflow_persists_one_scoped_ticket_per_session(tmp_path):
    from vanguard.intake_workflow import verify_workflow, write_workflow
    plan = {"spec": "Full specification", "tasks": [
        {"id": "first", "prompt": "Implement first", "paths": ["a.py"], "checks": [["test-a"]]},
        {"id": "second", "prompt": "Implement second", "paths": ["b.py"], "checks": [["test-b"]],
         "depends_on": ["first"]},
    ]}
    write_workflow(tmp_path, plan, {"status": "ready", "requirements": {}}, "plan-hash")
    workflow = json.loads((tmp_path / "workflow.json").read_text(encoding="utf-8"))
    assert [stage["id"] for stage in workflow["stages"]] == [
        "formalize", "grill-with-docs", "to-spec", "to-tickets", "implement", "implement-spec"
    ]
    assert workflow["spec_sha256"] == hashlib.sha256(plan["spec"].encode()).hexdigest()
    second = json.loads((tmp_path / "tickets/second.json").read_text(encoding="utf-8"))
    assert second["task"] == plan["tasks"][1]
    assert second["session"] == "fresh"
    assert "Implement first" not in json.dumps(second)
    verify_workflow(tmp_path, plan, "plan-hash")
    (tmp_path / "tickets/second.json").write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="ticket changed"):
        verify_workflow(tmp_path, plan, "plan-hash")
