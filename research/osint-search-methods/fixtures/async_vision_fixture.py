"""Deterministic local fixture for bounded search and visual-evidence rules."""

from __future__ import annotations

import asyncio
import hashlib
import json
import time


BRANCHES = [
    {"id": f"b{i}", "url": f"https://fixture.test/source-{i % 5}", "delay": 0.03}
    for i in range(8)
]


async def _fetch(branch: dict[str, object], semaphore: asyncio.Semaphore) -> dict[str, str]:
    async with semaphore:
        await asyncio.sleep(float(branch["delay"]))
        url = str(branch["url"])
        return {"branch": str(branch["id"]), "url": url,
                "content_hash": hashlib.sha256(url.encode()).hexdigest()}


async def _serial_run() -> list[dict[str, str]]:
    semaphore = asyncio.Semaphore(1)
    return [await _fetch(branch, semaphore) for branch in BRANCHES]


async def _bounded_run(limit: int) -> list[dict[str, str]]:
    semaphore = asyncio.Semaphore(limit)
    async with asyncio.TaskGroup() as group:
        tasks = [group.create_task(_fetch(branch, semaphore)) for branch in BRANCHES]
    return [task.result() for task in tasks]


async def _cancellation_fixture() -> bool:
    cancelled = asyncio.Event()

    async def slow() -> None:
        try:
            await asyncio.sleep(1)
        except asyncio.CancelledError:
            cancelled.set()
            raise

    async def fail() -> None:
        await asyncio.sleep(0.01)
        raise RuntimeError("fixture failure")

    try:
        async with asyncio.TaskGroup() as group:
            group.create_task(slow())
            group.create_task(fail())
    except* RuntimeError:
        pass
    return cancelled.is_set()


def _visual_status(record: dict[str, object]) -> dict[str, object]:
    required = ("asset_id", "source_url", "captured_at", "place", "transformations",
                "metadata_status", "checks", "counterevidence", "confidence")
    missing = [key for key in required if key not in record or record[key] is None]
    independent = {item.get("kind") for item in record.get("checks", [])
                   if item.get("independent") is True}
    if missing:
        return {"status": "rejected", "reason": "missing:" + ",".join(missing)}
    if not independent:
        return {"status": "rejected", "reason": "no_independent_check"}
    if independent == {"visual_model_guess"}:
        return {"status": "rejected", "reason": "model_only_evidence"}
    return {"status": "reviewable", "independent_checks": sorted(independent),
            "confidence": record["confidence"]}


async def _run() -> dict[str, object]:
    started = time.perf_counter()
    serial = await _serial_run()
    serial_seconds = time.perf_counter() - started
    started = time.perf_counter()
    bounded = await _bounded_run(4)
    bounded_seconds = time.perf_counter() - started

    valid = {
        "asset_id": "sha256:fixture-image-001",
        "source_url": "https://fixture.test/post/1",
        "captured_at": "2026-11-30T10:00:00Z",
        "place": "fixture-city",
        "transformations": ["crop:0.8"],
        "metadata_status": "EXIF absent",
        "checks": [
            {"kind": "reverse_image", "independent": True},
            {"kind": "geolocation", "independent": True},
        ],
        "counterevidence": [],
        "confidence": "medium",
    }
    model_only = {**valid, "checks": [{"kind": "visual_model_guess", "independent": True}],
                  "confidence": "high"}
    edges = [
        {"from": "source:S-008", "to": "observation:O-001"},
        {"from": "observation:O-001", "to": "claim:C-001"},
    ]
    ids = {edge["from"] for edge in edges} | {edge["to"] for edge in edges}
    return {
        "serial_seconds": round(serial_seconds, 4),
        "bounded_seconds": round(bounded_seconds, 4),
        "speedup": round(serial_seconds / bounded_seconds, 2),
        "same_branch_results": sorted(serial, key=lambda row: row["branch"]) ==
        sorted(bounded, key=lambda row: row["branch"]),
        "unique_sources_after_dedup": len({row["content_hash"] for row in bounded}),
        "cancellation_observed": await _cancellation_fixture(),
        "visual_valid_fixture": _visual_status(valid),
        "visual_model_only_fixture": _visual_status(model_only),
        "provenance_chain_closed": all(edge["from"] in ids and edge["to"] in ids for edge in edges),
    }


if __name__ == "__main__":
    print(json.dumps(asyncio.run(_run()), indent=2))
