import copy

import pytest

from vanguard.contracts import ContractError, overlap, validate
from vanguard.gate import evaluate


def plan():
    return {"version": 1, "name": "Checkout", "spec": "Cart can be checked out once.",
            "tasks": [{"id": "cart", "title": "Cart", "prompt": "Implement the cart.",
                       "paths": ["src/"], "checks": [["{python}", "-c", "print('ok')"]]}],
            "integration_checks": [["{python}", "-c", "print('ok')"]]}


def test_accepts_dependency_graph():
    p = plan()
    t = copy.deepcopy(p["tasks"][0])
    t.update(id="checkout", depends_on=["cart"], paths=["api/"])
    p["tasks"].append(t)
    assert validate(p) is p


def test_task_risk_requires_explanation_and_escalates_approval():
    p = plan()
    p["risk_review"] = {"risk": "low", "human_gate_required": False}
    p["tasks"][0]["risk_review"] = {"risk": "high", "human_gate_required": True, "threats": []}
    with pytest.raises(ContractError, match="explain"):
        validate(p)
    p["tasks"][0]["risk_review"]["threats"] = ["Changes payment processing"]
    validate(p)
    assert evaluate(p)["required"]
    assert "cart" in " ".join(evaluate(p)["summary"])


def test_accepts_and_validates_durable_goal():
    p = plan()
    p["goal"] = {"objective": "Ship the checkout behavior", "success_criteria": ["Checks pass"],
                  "status": "active", "next_action": "cart", "source": "user-request"}
    assert validate(p) is p
    p["goal"]["status"] = "done"
    with pytest.raises(ContractError):
        validate(p)


@pytest.mark.parametrize("path", ["../other", "/root", "C:/secret", ".git/config", "src/../secret", "src/*.py"])
def test_rejects_escaping_or_ambiguous_write_scope(path):
    p = plan()
    p["tasks"][0]["paths"] = [path]
    with pytest.raises(ContractError):
        validate(p)


def test_rejects_cycle_and_unknown_blocker():
    p = plan()
    p["tasks"][0]["depends_on"] = ["missing"]
    with pytest.raises(ContractError):
        validate(p)
    p["tasks"][0]["depends_on"] = ["cart"]
    with pytest.raises(ContractError):
        validate(p)


@pytest.mark.parametrize("field,value", [
    ("prototype", {"needed": "yes", "artifact": "", "reason": ""}),
    ("risk_review", {"risk": "critical-but-unknown", "threats": [], "controls": [],
                      "human_gate_required": True}),
    ("risk_review", {"risk": "high", "threats": [7], "controls": [], "human_gate_required": True}),
    ("risk_review", {"risk": "low", "threats": [], "controls": [], "human_gate_required": "no"}),
])
def test_rejects_malformed_lifecycle_review_metadata(field, value):
    p = plan()
    p[field] = value
    with pytest.raises(ContractError):
        validate(p)


def test_scope_conflict_is_file_or_directory_aware():
    assert overlap(["src/"], ["src/cart.py"])
    assert overlap(["src/cart.py"], ["src/cart.py"])
    assert not overlap(["src/cart.py"], ["src/cart_test.py"])
    assert not overlap(["src/a/"], ["src/b/"])


def test_shell_string_is_not_an_argv():
    p = plan()
    p["tasks"][0]["checks"] = ["python test.py && echo done"]
    with pytest.raises(ContractError):
        validate(p)


def test_ci_and_gitignore_are_normal_project_files_but_git_metadata_is_not():
    p = plan()
    p["tasks"][0]["paths"] = [".gitignore", ".github/workflows/"]
    assert validate(p) is p
    p["tasks"][0]["paths"] = [".GIT/config"]
    with pytest.raises(ContractError):
        validate(p)


@pytest.mark.parametrize("confidence", [True, float("nan"), float("inf"), -0.01, 1.01, "0.5"])
def test_classification_requires_confidence_in_unit_interval(confidence):
    p = plan()
    p["tasks"][0]["classification"] = {
        "intent": "implement", "domain": "checkout", "rationale": "Update checkout behavior.",
        "confidence": 0.5, "tools": [], "unavailable": [],
    }
    assert validate(p) is p
    p["tasks"][0]["classification"]["confidence"] = confidence
    with pytest.raises(ContractError, match=r"cart.*confidence"):
        validate(p)
