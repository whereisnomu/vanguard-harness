"""Compare XML handoff sizes and serialization times without running a model."""

import argparse
import json
import statistics
import time
from pathlib import Path

from vanguard.capabilities import build_catalog
from vanguard.knowledge import knowledge_xml
from vanguard.xml_context import planner_xml, specification_sha256, ticket_xml, worker_xml


def measure(render, repeat):
    samples = []
    size = 0
    for _ in range(repeat):
        start = time.perf_counter()
        documents = render()
        samples.append(time.perf_counter() - start)
        size = sum(len(document.encode("utf-8")) for document in documents)
    return {"bytes": size, "median_seconds": round(statistics.median(samples), 6)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tasks", type=int, default=20)
    parser.add_argument("--spec-lines", type=int, default=2600)
    parser.add_argument("--repeat", type=int, default=5)
    args = parser.parse_args()
    if min(args.tasks, args.spec_lines, args.repeat) < 1:
        parser.error("All counts must be positive")
    spec = "Requirement <A> & evidence\n" * args.spec_lines
    context = {"spec": spec}
    tasks = [{"id": f"task-{i}", "paths": [f"src/file_{i}.py"], "prompt": "Implement slice"}
             for i in range(args.tasks)]
    digest = specification_sha256(spec)
    catalog = build_catalog(Path(__file__).resolve().parents[1] / ".agents" / "skills")
    payload = {"request": "Optimize handoffs", "worker_backend": "codex", "capability_catalog": catalog,
               "project_files": [f"src/module_{i}.py" for i in range(600)]}
    # Omitting the route disables projection. Restore its element size for comparison.
    unprojected = {key: value for key, value in payload.items() if key != "worker_backend"}
    unprojected_xml = planner_xml(unprojected).replace(
        "</vanguard_context>", "<worker_backend>codex</worker_backend></vanguard_context>")
    result = {
        "tasks": args.tasks, "spec_bytes": len(spec.encode("utf-8")),
        "catalog_skills": len(catalog["skills"]), "catalog_tools": len(catalog["tools"]),
        "planner_unprojected_bytes": len(unprojected_xml.encode("utf-8")),
        "planner_codex_bytes": len(planner_xml(payload).encode("utf-8")),
        "embedded_tickets": measure(lambda: [worker_xml(task, context) for task in tasks], args.repeat),
        "referenced_tickets": measure(lambda: [ticket_xml(task, context, digest) for task in tasks], args.repeat),
    }
    scoped_spec = "# Global rules\nAll tasks must run their checks.\n" + "".join(
        f"# Slice {i} {{#REQ-{i}}}\n" + ("Requirement <A> & evidence\n" * args.spec_lines)
        for i in range(args.tasks))
    routing = {"version": 1, "sections": {
        f"REQ-{i}": {"tasks": [task["id"]]} for i, task in enumerate(tasks)}}
    scoped = {"spec": scoped_spec, "spec_routing": routing, "spec_path": "../specification.md",
              "task_ids": [task["id"] for task in tasks]}
    full = {"spec": scoped_spec}
    result["scoped_spec_bytes"] = len(scoped_spec.encode())
    result["shared_knowledge_bytes"] = len(knowledge_xml(scoped_spec, "specification", routing,
                                                         scoped["task_ids"]).encode())
    result["full_worker_contexts"] = measure(lambda: [worker_xml(task, full) for task in tasks], args.repeat)
    result["scoped_worker_contexts"] = measure(lambda: [worker_xml(task, scoped) for task in tasks], args.repeat)
    result["note"] = "UTF-8 bytes and serialization time only; model tokens and quality require a Codex run."
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
