import json
import time

from test_control_plane_reconciliation import saved_run  # noqa: F401
from vanguard.app_transactions import AppTransactionJournal
from vanguard.reconciliation import app_operation_blocker, reconcile


def test_reconcile_blocks_expired_budget_without_control_plane(request):
    root = request.getfixturevalue("saved_run")(enabled=False, run_budget_seconds=60)
    contract_path = root / "run-budget-contract.json"
    contract = json.loads(contract_path.read_text(encoding="utf-8"))
    contract["budget"]["expires_at"] = time.time() - 1
    contract_path.write_text(json.dumps(contract), encoding="utf-8")
    state_path = root / "state.json"
    state = json.loads(state_path.read_text(encoding="utf-8"))
    state["run_budget"]["expires_at"] = contract["budget"]["expires_at"]
    state_path.write_text(json.dumps(state), encoding="utf-8")

    report = reconcile(root)

    assert report["decision"] == "blocked"
    assert any(item["reason"] == "run_budget_expired" for item in report["findings"])


def test_app_effect_after_interrupted_write_requires_explicit_reconcile(tmp_path):
    class Settings:
        name = "fixture"
        version = "1"
        value = 2

        def read(self, target):
            return self.value

    adapter = Settings()
    journal = AppTransactionJournal(tmp_path / "app-transactions.json")
    journal.plan(operation_id="switch", adapter=adapter, target="setting", value=4)
    adapter.value = 4
    before = journal.path.read_bytes()
    assert app_operation_blocker(tmp_path)["blocker"] == "app_operation_requires_reconcile"
    assert journal.path.read_bytes() == before
    result = journal.reconcile(operation_id="switch", adapter=adapter, target="setting")
    assert result["status"] == "applied"
    assert app_operation_blocker(tmp_path) is None
