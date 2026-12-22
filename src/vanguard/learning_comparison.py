"""Read-only outcome summaries and frozen comparisons of project episodes.

Episode references pin the canonical SHA-256 of an observation from outcomes.
Fixture-only manifests use a portable project identifier and never open the episode store.
"""

import json
import re
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from datetime import datetime
from decimal import Decimal

from .evaluation import is_link
from .learning_episodes import CATEGORIES, EVIDENCE_CLASSES, METRICS, STRATEGIES, EpisodeStore, fingerprint

GROUP_FIELDS = ("evidence_class", "category", "route_sha256", "strategy_sha256")
METRIC_FIELDS = ("cost_usd", "duration_seconds", "total_tokens")
OUTCOMES = ("accepted", "rejected", "unknown")
HEX = r"[0-9a-f]{64}"
SAFE_ID = r"[a-z][a-z0-9-]{0,39}"


def _match(pattern, value):
    return isinstance(value, str) and re.fullmatch(pattern, value) is not None


def _fields(value, fields):
    return isinstance(value, dict) and value.keys() == set(fields.split())


def _metrics(value):
    return isinstance(value, dict) and value.keys() <= METRICS.keys() and all(
        item is None or type(item) in METRICS[key] and 0 <= item <= 2**53
        for key, item in value.items()
    )


def _read_episodes(store):
    path = store.path
    for part in (path.parent, path, path.with_name("episodes.sqlite3-journal"),
                 path.with_name("episodes.sqlite3-wal"), path.with_name("episodes.sqlite3-shm")):
        try:
            if is_link(part.lstat()):
                raise ValueError("Linked episode store path")
        except FileNotFoundError:
            if part == path:
                return {}
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        return {key: _decode_episode(payload, key, store.project_id)
                for key, payload in db.execute("SELECT episode_id, payload FROM episodes ORDER BY episode_id")
                if _match(HEX, key)}


def _decode_episode(payload, key, project_id):
    try:
        row = _decode(payload)
    except ValueError:
        return None
    if not _fields(row, "schema_version project_id episode_id run_id task_id attempt category strategy "
                        "route_sha256 strategy_sha256 served_model_version_sha256 verification outcome "
                        "evidence_class evidence_ref checks metrics vanguard_revision"):
        return None
    if (type(row["schema_version"]) is not int or row["schema_version"] != 1
            or row["project_id"] != project_id or row["episode_id"] != key
            or not _match(r"[0-9a-f]{12}", row["run_id"]) or not _match(SAFE_ID, row["task_id"])
            or type(row["attempt"]) is not int or not 1 <= row["attempt"] <= 2**31 - 1
            or fingerprint([project_id, row["run_id"], row["task_id"], row["attempt"]]) != key
            or row["category"] not in tuple(CATEGORIES) or row["strategy"] not in tuple(STRATEGIES)
            or row["evidence_class"] not in tuple(EVIDENCE_CLASSES)
            or row["outcome"] not in OUTCOMES or row["verification"] not in ("verified", "unverified")
            or (row["verification"] == "verified") != (row["outcome"] == "accepted")
            or not _match(r"[0-9]{1,6}(\.[0-9]{1,6}){2}", row["vanguard_revision"])
            or not _metrics(row["metrics"]) or row["metrics"].keys() != METRICS.keys()
            or not _fields(row["checks"], "passed failed")
            or any(value is not None and (type(value) is not int or not 0 <= value <= 2**31 - 1)
                   for value in row["checks"].values())
            or any(row[field] is not None and not _match(HEX, row[field]) for field in
                   ("route_sha256", "strategy_sha256", "served_model_version_sha256"))):
        return None
    if row["evidence_ref"] is not None and not _match(
        rf"\.vanguard/runs/[0-9a-f]{{12}}/evaluation/{row['task_id']}/{row['attempt']}\.json",
        row["evidence_ref"],
    ):
        return None
    return row


def _object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate JSON field")
    return dict(sorted(result.items()))


def _decode(payload):
    return json.loads(payload, object_pairs_hook=_object)


def _summary(rows):
    verified = sum(row["verification"] == "verified" for row in rows)
    metrics = {}
    for key in METRIC_FIELDS:
        values = [row["metrics"][key] for row in rows if row["metrics"].get(key) is not None]
        total = None
        if values:
            total = sum(values) if key == "total_tokens" else float(sum(Decimal(str(v)) for v in values))
        metrics[key] = {"observed": len(values), "total": total}
    return {
        "attempts": len(rows), "verified": verified,
        "verified_coverage": verified / len(rows) if rows else None,
        **{outcome: sum(row["outcome"] == outcome for row in rows) for outcome in OUTCOMES},
        "metrics": metrics,
    }


def outcomes(learning_root, repo):
    store = EpisodeStore(learning_root, repo)
    grouped = defaultdict(list)
    incompatible = []
    for key, row in _read_episodes(store).items():
        if row is None:
            incompatible.append({"episode_id": key, "reason": "incompatible"})
        else:
            grouped[tuple(row[field] for field in GROUP_FIELDS)].append(row)
    groups = [
        {**dict(zip(GROUP_FIELDS, group)), **_summary(grouped[group]), "observations": grouped[group]}
        for group in sorted(grouped, key=lambda group: tuple(value or "" for value in group))
    ]
    return {"schema_version": 1, "project_id": store.project_id, "groups": groups,
            "incompatible": incompatible}

ARMS = ("baseline", "candidate")
# Two distinct, eligible scenario pairs within one category and evidence class.
MINIMUM_PAIRS = 2
FIXTURE_PROJECT = "fixture-only"
TIMESTAMP = r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z"


def _time(value):
    if not _match(TIMESTAMP, value):
        raise ValueError("Manifest times must use UTC YYYY-MM-DDTHH:MM:SSZ")
    return datetime.fromisoformat(value)


def _validate_ref(ref):
    common = "evidence_class evidence_id observed_at expires_at"
    if isinstance(ref, dict) and ref.get("evidence_class") == "fixture":
        if (not _fields(ref, common + " fixture_only outcome metrics")
                or ref["fixture_only"] is not True or not _match(SAFE_ID, ref["evidence_id"])
                or ref["outcome"] not in OUTCOMES or not _metrics(ref["metrics"])):
            raise ValueError("Invalid fixture evidence fields or values")
    elif (not _fields(ref, common + " episode_sha256")
          or ref["evidence_class"] not in ("live-route", "unknown")
          or not _match(HEX, ref["evidence_id"]) or not _match(HEX, ref["episode_sha256"])):
        raise ValueError("Invalid episode evidence fields or values")
    if _time(ref["observed_at"]) >= _time(ref["expires_at"]):
        raise ValueError("Invalid evidence validity interval")


def _manifest(path, project_id):
    frozen = _decode(path.read_text(encoding="utf-8"))
    if (not _fields(frozen, "schema_version project_id as_of baseline candidate scenarios")
            or type(frozen["schema_version"]) is not int or frozen["schema_version"] != 1):
        raise ValueError("Invalid comparison manifest fields or schema version")
    if frozen["project_id"] not in (project_id, FIXTURE_PROJECT):
        raise ValueError("Comparison manifest belongs to another project")
    _time(frozen["as_of"])
    for arm in ARMS:
        descriptor = frozen[arm]
        if (not _fields(descriptor, "label route_sha256 strategy_sha256")
                or not _match(SAFE_ID, descriptor["label"])
                or not all(_match(HEX, descriptor[key]) for key in GROUP_FIELDS[2:])):
            raise ValueError("Invalid comparison arm")
    if frozen["baseline"]["label"] == frozen["candidate"]["label"]:
        raise ValueError("Comparison labels must be distinct")
    if not isinstance(frozen["scenarios"], list) or not frozen["scenarios"]:
        raise ValueError("Manifest must contain at least one scenario")
    scenario_ids = set()
    for scenario in frozen["scenarios"]:
        if (not _fields(scenario, "scenario_id category baseline candidate")
                or not _match(SAFE_ID, scenario["scenario_id"])
                or scenario["category"] not in tuple(CATEGORIES)):
            raise ValueError("Invalid comparison scenario")
        if scenario["scenario_id"] in scenario_ids:
            raise ValueError("Duplicate comparison scenario ID")
        scenario_ids.add(scenario["scenario_id"])
        for arm in ARMS:
            _validate_ref(scenario[arm])
            if frozen["project_id"] == FIXTURE_PROJECT and scenario[arm]["evidence_class"] != "fixture":
                raise ValueError("Fixture-only project requires fixture-only evidence")
    frozen["scenarios"].sort(key=lambda scenario: scenario["scenario_id"])
    return frozen


def _observation(ref, episodes, expected, as_of, duplicate):
    evidence_id = ref["evidence_id"]
    fixture = ref["evidence_class"] == "fixture"
    row = {**ref, "verification": "synthetic"} if fixture else episodes.get(evidence_id)
    if duplicate:
        return row, "conflicting"
    if as_of >= ref["expires_at"]:
        return row, "stale"
    if as_of < ref["observed_at"]:
        return row, "incompatible"
    if row is None:
        return None, "incompatible" if evidence_id in episodes else "missing"
    if not fixture:
        if fingerprint(row) != ref["episode_sha256"]:
            return row, "conflicting"
        if any(row[key] != value for key, value in expected.items()):
            return row, "incompatible"
        if row["evidence_class"] == "unknown" or row["outcome"] == "unknown":
            return row, "unknown"
        if row["verification"] != "verified":
            return row, "unverified"
    return row, "unknown" if row["outcome"] == "unknown" else None


def _strata(cases):
    groups = defaultdict(list)
    for case in cases:
        for arm, observation in case["observations"].items():
            group = (observation["evidence_class"], case["category"])
            groups[group].append((arm, observation))
    results = []
    for (evidence_class, category), observations in sorted(groups.items()):
        baseline, candidate = ([row for side, row in observations if side == arm] for arm in ARMS)
        eligible_pairs = sum(row["eligible"] for row in baseline)
        results.append({
            "evidence_class": evidence_class, "category": category, "eligible_pairs": eligible_pairs,
            "status": "sufficient" if eligible_pairs >= MINIMUM_PAIRS else "insufficient",
            **{arm: {**_summary([item["record"] for item in rows if item["record"] is not None]),
                     "references": len(rows), "eligible": sum(item["eligible"] for item in rows),
                     "eligible_outcomes": _summary([item["record"] for item in rows if item["eligible"]])}
               for arm, rows in zip(ARMS, (baseline, candidate))},
        })
    return results


def compare(learning_root, repo, path):
    store = EpisodeStore(learning_root, repo)
    frozen = _manifest(path, store.project_id)
    identities = Counter(case[arm]["evidence_id"] for case in frozen["scenarios"] for arm in ARMS)
    episodes = _read_episodes(store) if any(_match(HEX, key) for key in identities) else {}
    cases = []
    for case in frozen["scenarios"]:
        observations = {}
        for arm in ARMS:
            ref = case[arm]
            evidence_class, evidence_id = ref["evidence_class"], ref["evidence_id"]
            expected = {"category": case["category"], "evidence_class": evidence_class,
                        **{key: frozen[arm][key] for key in GROUP_FIELDS[2:]}}
            row, reason = _observation(ref, episodes, expected, frozen["as_of"],
                                       identities[evidence_id] > 1)
            recorded_class = row["evidence_class"] if row is not None else evidence_class
            observations[arm] = {"evidence_class": recorded_class, "reference": ref, "record": row,
                                 "reason": reason}
        baseline, candidate = observations.values()
        paired = (baseline["reason"] is None and candidate["reason"] is None
                  and baseline["evidence_class"] == candidate["evidence_class"])
        for observation in observations.values():
            observation["eligible"] = paired
            if not paired and observation["reason"] is None:
                observation["reason"] = "unpaired"
        cases.append({"scenario_id": case["scenario_id"], "category": case["category"],
                      "observations": observations})
    strata = _strata(cases)
    sufficient = any(group["status"] == "sufficient" for group in strata)
    proposal_eligible = all(group["evidence_class"] == "live-route"
                            and group["status"] == "sufficient"
                            and group["baseline"]["references"] == group["candidate"]["references"]
                            == group["eligible_pairs"] for group in strata)
    return {
        "schema_version": 1, "project_id": frozen["project_id"], "as_of": frozen["as_of"],
        "baseline": frozen["baseline"], "candidate": frozen["candidate"],
        "manifest_sha256": fingerprint(frozen), "evidence_sha256": fingerprint(cases),
        "minimum_sample_rule": {"eligible_pairs_per_category_and_evidence_class": MINIMUM_PAIRS},
        "status": "sufficient" if sufficient else "insufficient",
        "recommendation": "review" if sufficient else "gather_evidence",
        "limitations": [
            "Fixture data is synthetic and provides no live quality evidence.",
            "Validity windows and scenario assignments are supplied by the manifest author.",
            "Opaque route fingerprints do not establish the model version served.",
        ],
        "proposal_eligible": proposal_eligible, "strata": strata, "scenarios": cases,
    }
