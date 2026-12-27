from pathlib import Path

import pytest

from vanguard.contracts import ContractError, load, owns, validate

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
PROCEDURE = EXAMPLES / "evidence-driven-learning-procedure.json"


def test_examples_load_the_finalized_plan_and_a_bounded_procedure():
    implementation = load(EXAMPLES / "evidence-driven-learning-loop.json")
    assert [task["id"] for task in implementation["tasks"]] == [
        "controller-episodes", "offline-comparison", "proposal-review", "operator-handoff",
    ]
    followup = load(EXAMPLES / "evidence-driven-learning-loop-followup.json")
    assert [task["id"] for task in followup["tasks"]] == [
        "offline-comparison", "proposal-review", "operator-handoff",
    ]
    assert PROCEDURE.is_file(), "The offline procedure must be available as a reusable plan"
    procedure = load(PROCEDURE)
    tasks = procedure["tasks"]
    assert tasks[-1]["depends_on"] == [tasks[0]["id"]]
    assert procedure["risk_review"]["human_gate_required"] is True
    assert all(not owns("harness.toml", task["paths"]) for task in tasks)


@pytest.mark.parametrize(("field", "value", "message"), [
    ("paths", ["../outside.md"], "Unsafe path"),
    ("paths", [".git/config"], "Unsafe path"),
    ("paths", ["docs/*.md"], "literal"),
    ("skills", ["../unapproved"], "invalid skill names"),
    ("checks", ["vanguard learn compare && git push"], "argv arrays"),
])
def test_procedure_rejects_escaping_scope_and_shell_checks(field, value, message):
    procedure = load(PROCEDURE)
    procedure["tasks"][0][field] = value
    with pytest.raises(ContractError, match=message):
        validate(procedure)
