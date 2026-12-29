import json

from vanguard.agents import make_plan
from vanguard.contracts import validate


def draft():
    risk = {"risk": "low", "human_gate_required": False}
    tasks = []
    for name in ("filter", "cli", "tests"):
        tasks.append(dict(id=name, title=name, prompt="Implement " + name,
                          paths=["src/", "tests/"], risk_review=risk, small_feature="queue",
                          depends_on=[tasks[-1]["id"]] if tasks else [],
                          checks=[["verify", name]], classification=dict(
                              intent="implement", domain="queue", rationale="Queue filter",
                              confidence=0.9, tools=[], unavailable=[])))
    return dict(version=1, name="queue", spec="Implement filter and CLI", tasks=tasks,
                risk_review=risk, integration_checks=[["verify", "all"]])


def generate(plan):
    class Planner:
        def complete(self, messages):
            return {"content": json.dumps(plan)}, {}
    return make_plan(Planner(), "Implement queue filter and CLI", worker_backend="codex")


def test_small_feature_one_session():
    original = draft()
    plan = validate(json.loads(json.dumps(generate(original))))
    assert len(plan["tasks"]) == 1
    task = plan["tasks"][0]
    assert task["checks"] == [t["checks"][0] for t in original["tasks"]]
    assert all(t["prompt"] in task["prompt"] for t in original["tasks"])
    assert plan["integration_checks"] == original["integration_checks"]
    assert plan["sizing"]["planned_sessions"] == 1
    assert len(validate(original)["tasks"]) == 3


def test_review_waits_for_combined_task():
    plan = draft()
    plan["tasks"].append(dict(plan["tasks"][-1], id="review", role="reviewer",
                              small_feature="review", depends_on=["tests"]))
    result = generate(plan)
    assert [t["id"] for t in result["tasks"]] == ["filter", "review"]
    assert result["tasks"][1]["depends_on"] == ["filter"]


def test_keep_distinct_boundaries():
    for change in (dict(paths=["src/"]), dict(role="reviewer"), dict(depends_on=[]),
                   dict(recovery_checkpoint=True), dict(red={"check": 0, "contains": "failure"}),
                   dict(risk_review={"risk": "moderate", "human_gate_required": False})):
        plan = draft()
        plan["tasks"][1].update(change)
        result = generate(plan)
        assert result["tasks"] == plan["tasks"]
        assert result["sizing"]["planned_sessions"] == 3


def test_intermediate_consumer_needs_original_checkpoint():
    plan = draft()
    plan["tasks"].append(dict(plan["tasks"][1], id="consumer", small_feature="other"))
    assert generate(plan)["tasks"] == plan["tasks"]


def test_cli_saves_sized_codex_proposal(tmp_path, monkeypatch):
    from vanguard import cli
    from vanguard.launcher import create_project

    class Planner:
        def complete(self, messages):
            return {"content": json.dumps(draft())}, {}

    config = tmp_path / "harness.toml"
    config.write_text('default_profile = "codex"\n[profiles.codex]\nbackend = "codex"\n')
    request = tmp_path / "request.md"
    request.write_text("Implement queue filter and CLI")
    output = tmp_path / "plan.json"
    repo = create_project(tmp_path / "repo")
    monkeypatch.setattr(cli, "planner_for", lambda *_: Planner())
    monkeypatch.setattr(cli, "authorize_codex", lambda *_: None)
    assert cli.main(["--config", str(config), "plan", "--repo", str(repo),
                     "--request-file", str(request), "--out", str(output)]) == 0
    saved = validate(json.loads(output.read_text(encoding="utf8")))
    assert saved["sizing"]["proposed_tasks"] == 3
    assert len(saved["tasks"]) == 1
