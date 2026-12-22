import pytest

from vanguard.contracts import ContractError, validate


def plan():
    return {
        "version": 1,
        "name": "Strict outcomes",
        "spec": "A saved value persists.",
        "plan_contract": "outcomes-v1",
        "tasks": [{
            "id": "save",
            "title": "Save value",
            "prompt": "Implement persistence.",
            "paths": ["src/save.py"],
            "checks": [["{python}", "-m", "pytest"]],
            "requires": ["files", "terminal"],
            "outcomes": [{"id": "save-persists", "criterion": "Value survives reload", "required": True}],
            "verification": [{"outcome_id": "save-persists", "check_index": 0}],
            "execution_budget": {"worker_seconds": 900, "max_new_attempts": 2},
        }],
        "integration_checks": [["{python}", "-m", "pytest"]],
    }


def test_accepts_complete_opt_in_outcomes_contract():
    p = plan()
    assert validate(p) is p


def test_legacy_plan_remains_valid_without_strict_fields():
    p = plan()
    p.pop("plan_contract")
    p["tasks"][0].pop("requires")
    p["tasks"][0].pop("outcomes")
    p["tasks"][0].pop("verification")
    p["tasks"][0].pop("execution_budget")
    assert validate(p) is p


@pytest.mark.parametrize("mutation", [
    lambda p: p.update(plan_contract="outcomes-v2"),
    lambda p: p["tasks"][0].pop("requires"),
    lambda p: p["tasks"][0].update(requires=["telepathy"]),
    lambda p: p["tasks"][0].update(outcomes=[{"id": "bad id", "criterion": "ok", "required": True}]),
    lambda p: p["tasks"][0].update(verification=[]),
    lambda p: p["tasks"][0].update(verification=[{"outcome_id": "missing", "check_index": 0}]),
    lambda p: p["tasks"][0].update(verification=[{"outcome_id": "save-persists", "check_index": 1}]),
    lambda p: p["tasks"][0].update(execution_budget={"worker_seconds": 0, "max_new_attempts": 2}),
    lambda p: p["tasks"][0].update(execution_budget={"worker_seconds": 900, "max_new_attempts": 99}),
    lambda p: p["tasks"][0].update(paths=["src/"]),
    lambda p: p["tasks"][0].update(paths=[f"src/{i}.py" for i in range(7)]),
])
def test_rejects_ambiguous_or_invalid_strict_contract(mutation):
    p = plan()
    mutation(p)
    with pytest.raises(ContractError):
        validate(p)


def test_required_outcomes_must_be_covered():
    p = plan()
    p["tasks"][0]["verification"] = []
    with pytest.raises(ContractError):
        validate(p)
