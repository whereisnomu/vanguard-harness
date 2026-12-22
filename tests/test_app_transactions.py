import json
import multiprocessing
import math
import os
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from vanguard.app_transactions import AppTransactionJournal


class FakeAdapter:
    name = "fake-settings"
    version = "1"

    def __init__(self, value=2, *, fail_after_write=False, fail_before_write=False):
        self.value = value
        self.reads = 0
        self.writes = 0
        self.fail_after_write = fail_after_write
        self.fail_before_write = fail_before_write
        self.before_write = None

    def read(self, target):
        self.reads += 1
        return self.value

    def write(self, target, value, *, expected):
        assert self.value == expected
        if self.before_write is not None:
            self.before_write()
        self.writes += 1
        if self.fail_before_write:
            self.fail_before_write = False
            raise TimeoutError("uncertain completion")
        self.value = value
        if self.fail_after_write:
            self.fail_after_write = False
            raise TimeoutError("uncertain completion")


class WrongVersionAdapter(FakeAdapter):
    version = "2"


def _apply_in_process(journal_path, operation_id, value, barrier, results):
    adapter = FakeAdapter()
    journal = AppTransactionJournal(journal_path)
    barrier.wait(timeout=8)
    try:
        result = journal.apply(operation_id=operation_id, adapter=adapter, target="settings", value=value)
        results.put((result["status"], adapter.writes))
    except RuntimeError:
        results.put(("blocked", adapter.writes))


def test_intent_is_durable_before_write_and_uncertain_effect_reconciles_without_duplicate(tmp_path):
    journal_path = tmp_path / "journal.json"
    adapter = FakeAdapter(fail_after_write=True)
    journal = AppTransactionJournal(journal_path)

    def check_intent():
        saved = json.loads(journal_path.read_text(encoding="utf-8"))["transactions"][0]
        assert saved["status"] == "planned"
        assert saved["operation_id"] == "op-1"
        assert saved["before"] == 2 and saved["intent"] == 4

    adapter.before_write = check_intent
    uncertain = journal.apply(operation_id="op-1", adapter=adapter, target="settings", value=4)
    assert uncertain["status"] == "unknown"
    assert adapter.writes == 1

    reconciled = journal.apply(operation_id="op-1", adapter=adapter, target="settings", value=4)
    assert reconciled["status"] == "applied"
    assert adapter.writes == 1
    saved = json.loads(journal_path.read_text(encoding="utf-8"))["transactions"][0]
    assert saved["result"] == "reconciled_intent"
    assert saved["after"] == 4


def test_unknown_state_that_still_matches_before_is_read_before_retry(tmp_path):
    adapter = FakeAdapter(fail_before_write=True)
    journal = AppTransactionJournal(tmp_path / "journal.json")
    first = journal.apply(operation_id="op-2", adapter=adapter, target="settings", value=4)
    reads_after_first = adapter.reads
    assert first["status"] == "unknown" and adapter.value == 2

    result = journal.apply(operation_id="op-2", adapter=adapter, target="settings", value=4)
    assert adapter.reads > reads_after_first
    assert result["status"] == "applied"
    assert adapter.writes == 2 and adapter.value == 4


def test_repeated_operation_id_is_idempotent_and_rejects_different_intent(tmp_path):
    adapter = FakeAdapter()
    journal = AppTransactionJournal(tmp_path / "journal.json")
    plan = journal.plan(operation_id="op-3", adapter=adapter, target="settings", value=4)
    assert journal.plan(operation_id="op-3", adapter=adapter, target="settings", value=4) == plan
    with pytest.raises(ValueError, match="different intent"):
        journal.apply(operation_id="op-3", adapter=adapter, target="settings", value=5)
    assert journal.apply(operation_id="op-3", adapter=adapter, target="settings", value=4)["status"] == "applied"
    assert adapter.writes == 1


def test_simultaneous_plans_for_one_target_allow_only_one_active_operation(tmp_path):
    journal_path = tmp_path / "journal.json"
    adapter = FakeAdapter()
    barrier = threading.Barrier(3)

    def plan(operation_id, value):
        journal = AppTransactionJournal(journal_path)
        barrier.wait(timeout=3)
        try:
            return journal.plan(operation_id=operation_id, adapter=adapter, target="settings", value=value)
        except RuntimeError as error:
            return error

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(plan, "op-a", 4), pool.submit(plan, "op-b", 6)]
        barrier.wait(timeout=3)
        results = [future.result(timeout=3) for future in futures]

    assert sum(isinstance(result, dict) for result in results) == 1
    assert sum(isinstance(result, RuntimeError) for result in results) == 1
    assert len(json.loads(journal_path.read_text(encoding="utf-8"))["transactions"]) == 1
    assert adapter.writes == 0


def test_follow_up_methods_reject_adapter_or_target_mismatch_before_read_or_write(tmp_path):
    adapter = FakeAdapter()
    journal = AppTransactionJournal(tmp_path / "journal.json")
    journal.apply(operation_id="op-4", adapter=adapter, target="settings", value=4)
    reads_before = adapter.reads
    writes_before = adapter.writes
    wrong_version = WrongVersionAdapter(value=adapter.value)

    wrong_version_reads = wrong_version.reads
    wrong_version_writes = wrong_version.writes
    calls = [
        lambda: journal.verify(operation_id="op-4", adapter=wrong_version, target="settings"),
        lambda: journal.reconcile(operation_id="op-4", adapter=adapter, target="other-settings"),
        lambda: journal.rollback(operation_id="op-4", adapter=wrong_version, target="settings"),
        lambda: journal.rollback(operation_id="op-4", adapter=adapter, target="other-settings"),
    ]
    for call in calls:
        with pytest.raises(ValueError, match="identity mismatch"):
            call()
    assert adapter.reads == reads_before
    assert adapter.writes == writes_before
    assert wrong_version.reads == wrong_version_reads
    assert wrong_version.writes == wrong_version_writes


def test_rollback_conflict_preserves_later_external_value(tmp_path):
    adapter = FakeAdapter()
    journal = AppTransactionJournal(tmp_path / "journal.json")
    journal.apply(operation_id="op-5", adapter=adapter, target="settings", value=4)
    adapter.value = 8
    writes_before = adapter.writes

    result = journal.rollback(operation_id="op-5", adapter=adapter, target="settings")
    assert result["status"] == "conflict"
    assert adapter.value == 8
    assert adapter.writes == writes_before


def test_simultaneous_processes_allow_only_one_active_operation(tmp_path):
    context = multiprocessing.get_context("spawn")
    barrier = context.Barrier(2)
    results = context.Queue()
    journal_path = str(tmp_path / "journal.json")
    processes = [
        context.Process(target=_apply_in_process,
                        args=(journal_path, "process-a", 4, barrier, results)),
        context.Process(target=_apply_in_process,
                        args=(journal_path, "process-b", 6, barrier, results)),
    ]
    for process in processes:
        process.start()
    for process in processes:
        process.join(timeout=12)
    assert all(process.exitcode == 0 for process in processes)
    outcomes = [results.get(timeout=3) for _ in processes]
    assert sorted(status for status, _ in outcomes) == ["applied", "blocked"]
    assert sum(writes for _, writes in outcomes) == 1


@pytest.mark.skipif(os.name != "nt", reason="Windows byte-range locking")
def test_transaction_waits_for_an_empty_locked_file(tmp_path):
    import msvcrt

    path = tmp_path / "journal.json"
    started = threading.Event()

    def plan():
        started.set()
        return AppTransactionJournal(path).plan(
            operation_id="op-lock", adapter=FakeAdapter(), target="settings", value=4)

    with (tmp_path / "journal.json.lock").open("w+b") as lock, ThreadPoolExecutor(1) as pool:
        msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
        try:
            pending = pool.submit(plan)
            assert started.wait(timeout=3)
            with pytest.raises(TimeoutError):
                pending.result(timeout=0.3)
        finally:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
        assert pending.result(timeout=5)["status"] == "planned"


def test_non_finite_numbers_are_rejected_before_adapter_read(tmp_path):
    adapter = FakeAdapter()
    journal = AppTransactionJournal(tmp_path / "journal.json")
    for value in (math.nan, math.inf, -math.inf):
        with pytest.raises(ValueError, match="finite"):
            journal.plan(operation_id=f"op-{value!r}", adapter=adapter, target="settings", value=value)
    assert adapter.reads == 0
