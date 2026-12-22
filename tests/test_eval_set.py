import copy
import json

from vanguard.cli import main
from vanguard.eval_set import CASES, run_case, run_eval_set


def test_regression_eval_set_passes():
    result = run_eval_set()
    assert result["ok"] is True
    assert result["total"] == len(CASES)
    assert result["failed"] == 0
    assert result["model_required"] is False
    for case in result["cases"]:
        assert case["ok"] is True, case
        assert case["failures"] == []
        assert case["actual"] is not None


def test_eval_set_reports_a_wrong_expectation():
    case = copy.deepcopy(CASES[0])
    case["expected"]["status"] = "failed"
    result = run_case(case)
    assert result["ok"] is False
    assert result["failures"] == [{
        "key": "status", "expected": "failed", "actual": "complete",
    }]


def test_eval_set_unknown_case_fails():
    result = run_eval_set(["missing-case"])
    assert result["ok"] is False
    assert result["failed"] == 1
    assert result["cases"][0]["failures"][0]["message"] == "unknown eval case"


def test_eval_set_cli_reports_json_and_exit_code(capsys):
    assert main(["eval-set", "gate-low-risk-read-only"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["ok"] is True
    assert [case["id"] for case in result["cases"]] == ["gate-low-risk-read-only"]

    assert main(["eval-set", "missing-case"]) == 1
    result = json.loads(capsys.readouterr().out)
    assert result["ok"] is False
