"""Opt-in, measured diagnostic routing within one trusted data boundary."""

import hashlib
import json
import math
from dataclasses import dataclass

from .redact import redact, secrets_from_environ


def _clean(value):
    return redact(str(value), secrets_from_environ())[:4000]


@dataclass(frozen=True)
class Route:
    name: str
    version: str
    boundary: str
    classify: object
    search: object


class AuxiliaryRouter:
    """Adapters and measurements must be supplied by the trusted controller.

    Adapters must enforce request deadlines and raise TimeoutError.
    Qualification uses the same labeled cases for both routes. A route cannot
    change the data boundary, and runtime failures retain the baseline result.
    """

    def __init__(self, project, baseline, candidate):
        self.project = str(project)
        self.baseline, self.candidate = baseline, candidate
        self.report = None

    @staticmethod
    def _ranking(value, rows):
        ids = [row["id"] for row in rows]
        if (not isinstance(value, list) or not all(isinstance(item, str) for item in value)
                or len(value) != len(ids) or set(value) != set(ids) or len(set(ids)) != len(ids)):
            raise ValueError("Invalid search ranking")
        return value

    @staticmethod
    def _safe_rows(rows):
        return [{"id": row["id"], **({"content": _clean(row["content"])}
                                    if "content" in row else {})} for row in rows]

    def qualify(self, cases, measurements=None):
        self.report = {"enabled": False, "reason": "insufficient_evidence"}
        if (not self.project or not self.baseline.boundary or self.baseline.boundary != self.candidate.boundary
                or not self.baseline.version or not self.candidate.version
                or self.baseline.name == self.candidate.name):
            self.report["reason"] = "boundary_or_identity"
            return self.report
        if (not isinstance(cases, list) or not cases or not all(isinstance(c, dict) for c in cases)
                or not all(isinstance(c.get("id"), str) and c["id"] for c in cases)
                or len({c["id"] for c in cases}) != len(cases)
                or {c.get("kind") for c in cases} != {"classify", "search"}):
            return self.report
        scores = {}
        try:
            self.report["cases_sha256"] = hashlib.sha256(json.dumps(cases, sort_keys=True).encode()).hexdigest()
            for label, route in (("baseline", self.baseline), ("candidate", self.candidate)):
                correct = {"classify": 0, "search": 0}
                for case in cases:
                    query = _clean(case["input"])
                    if case["kind"] == "classify":
                        value = route.classify(query)
                    else:
                        rows = case["rows"]
                        value = self._ranking(route.search(query, self._safe_rows(rows)), rows)
                    correct[case["kind"]] += value == case["expected"]
                scores[label] = {"correct": sum(correct.values()), "by_kind": correct,
                                 "total": len(cases), "name": _clean(route.name),
                                 "version": _clean(route.version)}
        except (ValueError, KeyError, TypeError, OSError, RuntimeError, TimeoutError):
            self.report["reason"] = "evaluation_failed"
            return self.report
        self.report.update(scores)
        if any(scores["candidate"]["by_kind"][kind] < scores["baseline"]["by_kind"][kind]
               for kind in ("classify", "search")):
            self.report["reason"] = "quality_regression"
            return self.report
        try:
            metrics = {arm: {key: measurements[arm][key] for key in ("seconds", "cost")}
                       for arm in ("baseline", "candidate")}
            if any(type(n) not in (int, float) or not math.isfinite(n) or n < 0
                   for values in metrics.values() for n in values.values()):
                return self.report
        except (TypeError, KeyError):
            return self.report
        self.report["measurements"] = metrics
        base, candidate = metrics.values()
        if all(candidate[k] <= base[k] for k in base) and any(candidate[k] < base[k] for k in base):
            self.report.update(enabled=True, reason="measured_gain")
        else:
            self.report["reason"] = "no_measured_gain"
        return self.report

    def _enabled(self, project):
        return str(project) == self.project and bool(self.report and self.report["enabled"])

    def classify(self, project, text, baseline):
        if self._enabled(project):
            try:
                value = self.candidate.classify(_clean(text))
                if value in ("check", "environment", "timeout", "unknown"):
                    return value
            except (ValueError, TypeError, OSError, RuntimeError, TimeoutError):
                pass
        return baseline

    def rank(self, project, query, rows):
        if self._enabled(project) and rows:
            try:
                # Only existing project facts may be returned by the adapter.
                safe = self._safe_rows(rows)
                ids = self._ranking(self.candidate.search(_clean(query), safe), rows)
                lookup = {row["id"]: row for row in rows}
                return [lookup[key] for key in ids]
            except (ValueError, KeyError, TypeError, OSError, RuntimeError, TimeoutError):
                pass
        return rows
