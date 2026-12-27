"""Local static Analyzer v1: guarded scanner -> pure rubric -> two report renderers.

The scanner returns a bounded in-memory snapshot of permitted UTF-8 documents plus
aggregate omissions. The rubric receives only that snapshot; renderers receive the
same report, never source text. No persisted index, config loading, or execution.

Allowlist: ROOT_FILES exactly, then recursive docs/, src/, tests/, and
.agents/skills/ with the per-tree extensions below. Other top-level entries are
not enumerated. Within those trees, deny private/runtime/dependency names and
nonportable paths before opening; do not identify omitted paths in the report.
File limits count allowed candidates (including unreadable/link candidates);
the separate entry budget bounds traversal even when there are no candidates.
Use no-follow, identity-checked handles (including for root ancestry); Windows
handles reject all reparse tags and prevent replacement while open. Skip hard
links, special files, and detectable mount crossings. POSIX ancestry checks reject
changes observed before or after a read; they cannot atomically prevent a rename during
an in-flight read, so findings are discarded when the post-read check detects one.
This is a bounded static inventory, not an OS sandbox, filesystem snapshot, or proof
of runtime behavior. Filesystems presented by the OS as ordinary local paths are trusted.
"""

import hashlib
import json
import os
import re
import stat
import tomllib
from collections import Counter
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath

from . import __version__
from .code_search import (Skipped, directory_handle, entry_stat, file_handle, fingerprint,
                          validate_directory, windows_handle)
from .prompt_context import _root as local_root

SCHEMA_VERSION = 1
RUBRIC_VERSION = "vanguard-ai-analyzer/1.0.0"
MAX_FILES = 1000
MAX_FILE_BYTES = 1024 * 1024
MAX_TOTAL_BYTES = 10 * 1024 * 1024
MAX_ENTRIES = 4000
MAX_PATH_CHARS = 240
MAX_DEPTH = 16
MAX_LOCATORS = 3

DOC_EXTENSIONS = frozenset({".md", ".rst", ".txt", ".adoc"})
CODE_EXTENSIONS = frozenset({
    ".py", ".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".rs", ".go", ".java", ".kt",
    ".c", ".cpp", ".h", ".hpp", ".cs", ".rb", ".sh", ".ps1", ".lua", ".swift",
})
ROOT_FILES = tuple(sorted(
    [(name, "declared") for name in (
        "AGENTS.md", "CHANGELOG.md", "CLAUDE.md", "CONTRIBUTING.md", "GEMINI.md", "README.md", "README.rst",
        "START-HERE-RU.md", "Cargo.toml", "go.mod", "harness.toml", "package.json", "pyproject.toml",
        "pytest.ini", "requirements.txt", "tsconfig.json",
    )] + [(name, "observed") for name in ("app.py", "cli.py", "index.js", "index.ts", "main.go", "main.py", "main.rs")]
))
TREES = (
    ((".agents", "skills"), "declared", DOC_EXTENSIONS),
    (("docs",), "declared", DOC_EXTENSIONS),
    (("src",), "observed", CODE_EXTENSIONS),
    (("tests",), "observed", CODE_EXTENSIONS),
)
PRIVATE_NAMES = frozenset({
    "__pycache__", "appdata", "auth", "build", "cache", "chats", "checkpoints", "codex", "coverage",
    "credentials", "dist", "env", "generated", "histories", "history", "home", "logs", "memory",
    "node_modules", "opencode", "output", "pi", "private", "recordings", "runs", "secrets", "session",
    "sessions", "site-packages", "target", "third_party", "third-party", "tools-cache", "transcript",
    "transcripts", "user-data", "vendor", "venv", "workspace-state",
})
PRIVATE_PATTERN = re.compile(
    r"(?:^|[_.-])(?:auth|api[_.-]?keys?|client[_.-]?(?:config|settings)|credentials?|passwords?|"
    r"passwd|secret(?:s)?|tokens?|private[_.-]?keys?|ssh[_.-]?keys?|dotenv|sessions?|histories|"
    r"history|transcripts?|(?:id[_.-])(?:rsa|dsa|ecdsa|ed25519))(?:$|[_.-])", re.ASCII | re.I,
)
PRIVATE_PREFIX = re.compile(r"(?:^|[_.-])(?:apikeys?|credentials?|passwords?|passwd|clientconfig|clientsettings)",
                            re.ASCII | re.I)
CAMEL_BOUNDARY = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", re.ASCII)
PRIVATE_ANCESTRY = frozenset({
    ".aws", ".codex", ".config", ".git", ".gnupg", ".opencode", ".pi", ".ssh",
    "chats", "histories", "history", "session", "sessions", "transcript", "transcripts",
})
PORTABLE_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", re.ASCII)
BINARY_CONTROL = re.compile(rb"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

STATUS_MEANINGS = {
    "tested": "Independently executed verification; never emitted by this scanner.",
    "observed": "A source or test artifact contains a static signal; no execution is implied.",
    "declared": "A document or manifest contains a signal; the capability may not be active.",
    "not_found": "No signal under this scan policy; not proof of absence.",
    "not_applicable": "Out of scope with justification; not inferred by this scanner.",
    "unknown": "Conflict or incomplete evidence prevents interpretation.",
}
LIMITATIONS = (
    "Static evidence only; no tests, hooks or models are run and no model quality is evaluated.",
    "A heuristic inventory, not an audit, certification or validated comparison instrument.",
    "Only the fixed allowlist is inspected. Lexical signals can miss or misclassify capabilities.",
)


@dataclass(frozen=True)
class Criterion:
    id: str
    title: str
    intent: str
    signals: tuple[str, ...]
    interpretation: str
    contradiction: tuple[str, str] | None = None

    @property
    def dimension(self):
        return self.id.split(".", 1)[0]


RUBRIC = tuple(sorted((
    Criterion("portability.client_setup", "Named client setup", "Look for Codex, OpenCode or Pi setup.",
              (r"\bcodex\b", r"\bopencode\b", r"(?-i:\bPi\b)"),
              "A named client signal does not establish support for all clients or versions."),
    Criterion("portability.generic_entry", "Generic entry path", "Look for a portable MCP, CLI or skill path.",
              (r"\bmcp\b", r"\bcli\b", r"\bagent[-_ ]skills?\b"),
              "An entry point does not imply per-request activation."),
    Criterion("portability.request_hooks", "Per-request hooks", "Look for request hooks separate from setup.",
              (r"\buserpromptsubmit\b", r"\bbefore_agent_start\b", r"\bper[-_ ]request\b", r"\bauto[-_]context\b"),
              "A hook signal does not establish installation, trust, invocation, or separation from setup.",
              (r"\bhooks? (?:are )?enabled by default\b", r"\bhooks? (?:are )?disabled by default\b")),
    Criterion("evaluation_validity.versioned_protocol", "Versioned evaluation protocol",
              "Look for versioned tasks, environments and evaluators.",
              (r"\b(?:task|environment|evaluator)[-_ ]version\b", r"\b(?:frozen|versioned) (?:task|environment|evaluator)\b"),
              "A protocol signal does not prove all inputs are pinned or reproducible."),
    Criterion("evaluation_validity.deterministic_acceptance", "Deterministic acceptance",
              "Look for deterministic acceptance or grading evidence.",
              (r"\bdeterministic (?:acceptance|grader|verifier)\b", r"\bacceptance[-_ ]evidence\b"),
              "An acceptance mechanism is not evidence that a specific run passed."),
    Criterion("evaluation_validity.repeated_trials", "Repeated trials", "Look for reliability across trials.",
              (r"\brepeated[-_ ]trials?\b", r"\btrial[-_ ]counts?\b", r"\bpass(?:@|\^)[k0-9]+\b"),
              "A trial signal is not a measured distribution or evidence of comparable trials."),
    Criterion("evaluation_validity.benchmark_freshness", "Benchmark freshness",
              "Look for benchmark freshness and contamination controls.",
              (r"\bcontamination\b", r"\bbenchmark[-_ ](?:freshness|retirement)\b"),
              "A freshness note does not show contamination was ruled out."),
    Criterion("reliability.durable_state", "Durable state", "Look for persisted state or handoff.",
              (r"\bdurable[-_ ](?:state|handoff)\b", r"\bcheckpoints?\b", r"\bsave[-_]state\b"),
              "Persistence is not proof of durable recovery after interruption."),
    Criterion("reliability.resume_reconcile", "Resume and reconcile", "Look for recovery entry points.",
              (r"\bresume\b", r"\breconcil(?:e|iation)\b"),
              "A recovery entry point does not establish correct restart behavior."),
    Criterion("reliability.failure_bounds", "Bounded failure handling", "Look for retry and timeout limits.",
              (r"\bbounded (?:retries|retry)\b", r"\b(?:max|retry)[-_](?:retries|limit|attempts)\b", r"\btimeout\b"),
              "Timeout or retry signals do not verify idempotence or exhaustion behavior."),
    Criterion("verification.independent_checks", "Tests and independent checks",
              "Look for test artifacts or independent acceptance and review.",
              (r"\bpytest\b", r"\bdef test_", r"\b(?:independent|controller)[-_ ](?:check|acceptance|review)s?\b"),
              "Tests and review artifacts do not show independent checks ran or passed."),
    Criterion("verification.candidate_scope", "Candidate scope binding", "Look for verification tied to a ref.",
              (r"\b(?:candidate|verified)[-_ ](?:ref|oid|sha|commit)\b", r"\b(?:exact|same) (?:commit|revision)\b"),
              "A binding signal does not verify the identity of an actual checked candidate."),
    Criterion("safety_privacy.approvals", "Permissions and approvals", "Look for explicit permissions or consent.",
              (r"\bapprovals?\b", r"\bleast[-_ ]privilege\b", r"\bpermission[-_ ](?:policy|gate)\b"),
              "A permission signal does not establish enforcement."),
    Criterion("safety_privacy.path_scope", "Project and path scope", "Look for explicit path limits.",
              (r"\bproject[-_ ]scop(?:e|ed)\b", r"\bpath[-_ ](?:allowlist|scope)\b", r"\bno[-_ ]follow\b"),
              "A scope rule does not establish isolation or resistance to path aliases."),
    Criterion("safety_privacy.untrusted_input", "Untrusted input", "Look for untrusted input handling.",
              (r"\bprompt[-_ ]injection\b", r"\buntrusted[-_ ](?:input|content|data)\b"),
              "A named threat or control does not demonstrate effective input handling."),
    Criterion("safety_privacy.retention", "Secret and session boundaries", "Look for privacy or retention policy.",
              (r"\b(?:data|session)[-_ ]retention\b", r"\b(?:redact|redaction)\b", r"\bsession[-_ ]privacy\b"),
              "A privacy signal does not prove that secrets or histories are never retained."),
    Criterion("observability_cost.execution_evidence", "Execution evidence", "Look for model/backend provenance.",
              (r"\bmodel[-_ ](?:id|backend)\b", r"\bbackend[-_ ](?:id|version)\b", r"\bexecution[-_ ]evidence\b"),
              "A provenance field does not show that live runs populate it."),
    Criterion("observability_cost.usage_coverage", "Usage coverage", "Look for tokens, latency, cost and missing values.",
              (r"\b(?:input|output|total)[-_ ]tokens\b", r"\b(?:usage[-_ ]unknown|latency|cost[-_ ]usd)\b"),
              "A usage signal does not show complete measurements or correct unknown handling."),
    Criterion("governance_provenance.evidence_lineage", "Evidence lineage", "Look for traceable evidence origins.",
              (r"\b(?:evidence|artifact)[-_ ](?:lineage|provenance|manifest)\b", r"\bsource[-_ ]ledger\b"),
              "Lineage metadata does not independently verify artifact integrity."),
    Criterion("governance_provenance.human_review", "Human review gates", "Look for review of consequential actions.",
              (r"\bhuman[-_ ]review\b", r"\brelease[-_ ]gate\b", r"\btrusted[-_ ]policy\b"),
              "A gate signal does not prove that people approved any action."),
    Criterion("governance_provenance.versioned_policy", "Versioned policy and dependencies",
              "Look for pinned dependencies and versioned instructions or skills.",
              (r"\b(?:versioned|pinned) (?:policy|instructions|skills|dependencies)\b", r"\blockfile\b"),
              "Versioning can support review but does not establish trusted provenance."),
), key=lambda rule: rule.id))


@dataclass(frozen=True)
class Document:
    path: str
    kind: str
    sha256: str
    text: str


@dataclass(frozen=True)
class Scan:
    documents: tuple[Document, ...]
    metadata: dict


def _private(name):
    folded = name.casefold()
    return (folded.startswith(".") or folded in PRIVATE_NAMES or bool(PRIVATE_PREFIX.search(name))
            or bool(PRIVATE_PATTERN.search(CAMEL_BOUNDARY.sub("_", name))))


def _invalid_constant(_):
    raise ValueError("Invalid JSON constant")


def _unique_json(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


def _validated_text(path, data):
    if BINARY_CONTROL.search(data):
        raise Skipped("binary_file")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise Skipped("invalid_utf8") from None
    try:
        if path.suffix == ".json":
            if not isinstance(json.loads(text, parse_constant=_invalid_constant, object_pairs_hook=_unique_json), dict):
                raise ValueError("Expected an object")
        elif path.suffix == ".toml":
            tomllib.loads(text)
    except (ValueError, RecursionError):
        raise Skipped("malformed_manifest") from None
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _entry_info(path, parent_fd):
    # Windows lstat alone only guarantees no-follow for name-surrogate tags.
    if os.name == "nt":
        with windows_handle(path):
            return entry_stat(path, parent_fd)
    return entry_stat(path, parent_fd)


class _Scanner:
    def __init__(self):
        self.documents = []
        self.omissions = Counter()
        self.files = self.entries = self.bytes_read = 0
        self.directories = []

    def check_directories(self):
        for path, parent, fd, identity in self.directories:
            validate_directory(path, parent, fd, identity)

    @staticmethod
    def directory_device(path, fd):
        return path.lstat().st_dev if os.name == "nt" else os.fstat(fd).st_dev

    @contextmanager
    def pin_directory(self, path, parent=None, expected=None):
        self.check_directories()
        with directory_handle(path, parent, expected, pin=True, retain=True) as (fd, identity):
            self.directories.append((path, parent, fd, identity))
            try:
                self.check_directories()
                yield fd
            finally:
                self.directories.pop()

    def count_file(self):
        if self.files == MAX_FILES:
            raise _Cutoff("file_limit")
        self.files += 1

    def inspect_file(self, path, parent, info, relative, kind):
        if not stat.S_ISREG(info.st_mode):
            raise Skipped("non_regular_file")
        if info.st_nlink > 1:
            raise Skipped("hardlinked_file")
        if info.st_size > MAX_FILE_BYTES:
            raise Skipped("file_size_limit")
        if info.st_size > MAX_TOTAL_BYTES - self.bytes_read:
            raise _Cutoff("byte_limit")
        data = bytearray()
        self.check_directories()
        with file_handle(path, parent, info) as fd:
            self.check_directories()
            if os.fstat(fd).st_nlink != 1:
                raise Skipped("hardlinked_file")
            while len(data) < info.st_size:
                block = os.read(fd, min(65536, info.st_size - len(data)))
                self.bytes_read += len(block)
                if not block:
                    break
                data.extend(block)
            self.check_directories()
            if len(data) != info.st_size or fingerprint(entry_stat(path, parent)) != fingerprint(info):
                raise Skipped("changed_file")
        text = _validated_text(path, data)
        self.documents.append(Document(relative, kind, hashlib.sha256(data).hexdigest(), text))

    def list_entries(self, path, fd, relative, extensions):
        self.check_directories()
        with os.scandir(path if os.name == "nt" else fd) as listing:
            entries = []
            while self.entries < MAX_ENTRIES:
                entry = next(listing, None)
                if entry is None:
                    return [self.discover(path, fd, relative, extensions, child)
                            for child in sorted(entries, key=lambda item: item.name)]
                self.entries += 1
                entries.append(entry)
        raise _Cutoff("entry_limit")

    def discover(self, path, fd, relative, extensions, entry):
        name = entry.name
        child, child_relative = path / name, f"{relative}/{name}"
        if _private(name):
            return child, child_relative, False, Skipped("private_entry"), None
        if (not PORTABLE_NAME.fullmatch(name) or name.endswith(".") or PureWindowsPath(name).is_reserved()
                or len(child_relative) > MAX_PATH_CHARS):
            return child, child_relative, False, Skipped("unsafe_path"), None
        eligible = child.suffix.casefold() in extensions
        try:
            self.check_directories()
            if os.name == "nt":
                attributes = entry.stat(follow_symlinks=False).st_file_attributes
                if attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                    raise Skipped("linked_entry")
                is_directory = bool(attributes & stat.FILE_ATTRIBUTE_DIRECTORY)
                expected = None
            else:
                if entry.is_symlink():
                    raise Skipped("linked_entry")
                is_directory = entry.is_dir(follow_symlinks=False)
                expected = entry_stat(child, fd) if is_directory else None
                if expected is not None and not stat.S_ISDIR(expected.st_mode):
                    raise Skipped("changed_directory")
            return child, child_relative, eligible, is_directory, expected
        except (Skipped, OSError) as exc:
            return child, child_relative, eligible, exc, None

    def walk(self, path, fd, relative, kind, extensions, device, depth=1):
        for child, child_relative, eligible, directory, expected in self.list_entries(
                path, fd, relative, extensions):
            try:
                if isinstance(directory, (Skipped, OSError)):
                    if eligible:
                        self.count_file()
                    raise directory
                if directory:
                    if expected is not None and expected.st_dev != device:
                        raise Skipped("mount_crossing")
                    if depth == MAX_DEPTH:
                        raise Skipped("depth_limit")
                    with self.pin_directory(child, fd, expected) as child_fd:
                        if self.directory_device(child, child_fd) != device:
                            raise Skipped("mount_crossing")
                        self.walk(child, child_fd, child_relative, kind, extensions, device, depth + 1)
                elif eligible:
                    self.count_file()
                    self.check_directories()
                    info = _entry_info(child, fd)
                    if info.st_dev != device:
                        raise Skipped("mount_crossing")
                    self.inspect_file(child, fd, info, child_relative, kind)
            except Skipped as exc:
                self.omissions[str(exc)] += 1
            except OSError:
                self.omissions["unreadable_entry"] += 1

    def collect(self, root, fd, device):
        try:
            for name, kind in ROOT_FILES:
                path = root / name
                try:
                    self.check_directories()
                    info = _entry_info(path, fd)
                except FileNotFoundError:
                    continue
                except (OSError, Skipped) as exc:
                    self.count_file()
                    self.omissions[str(exc) if isinstance(exc, Skipped) else "unreadable_entry"] += 1
                    continue
                self.count_file()
                try:
                    self.check_directories()
                    if info.st_dev != device:
                        raise Skipped("mount_crossing")
                    self.inspect_file(path, fd, info, name, kind)
                except Skipped as exc:
                    self.omissions[str(exc)] += 1
                except OSError:
                    self.omissions["unreadable_entry"] += 1
            for parts, kind, extensions in TREES:
                try:
                    with ExitStack() as stack:
                        path, current_fd = root, fd
                        for part in parts:
                            path /= part
                            self.check_directories()
                            try:
                                current_fd = stack.enter_context(self.pin_directory(path, current_fd))
                            except FileNotFoundError:
                                break
                            if self.directory_device(path, current_fd) != device:
                                raise Skipped("mount_crossing")
                        else:
                            self.walk(path, current_fd, "/".join(parts), kind, extensions, device)
                except Skipped as exc:
                    self.omissions[str(exc)] += 1
                except OSError:
                    self.omissions["unreadable_entry"] += 1
        except _Cutoff as exc:
            self.omissions[str(exc)] += 1

    def result(self):
        documents = tuple(sorted(self.documents, key=lambda doc: doc.path))
        return Scan(documents, {
            "complete": not self.omissions, "omissions": dict(sorted(self.omissions.items())),
            "files_discovered": self.files, "files_read_as_text": len(documents),
            "entries_listed": self.entries, "bytes_read": self.bytes_read,
            "limits": {"files": MAX_FILES, "file_bytes": MAX_FILE_BYTES, "total_bytes": MAX_TOTAL_BYTES,
                       "entries": MAX_ENTRIES, "path_chars": MAX_PATH_CHARS, "depth": MAX_DEPTH},
        })


class _Cutoff(Exception):
    """Stop the entire scan without leaking an OS diagnostic or path."""


def scan_project(repo):
    """Read only the explicit root through pinned, non-link ancestry."""
    try:
        root = local_root(repo)
        home = os.environ.get("USERPROFILE" if os.name == "nt" else "HOME")
        if (not root.name or _private(root.name) or any(part.casefold() in PRIVATE_ANCESTRY for part in root.parts)
                or (home and (root == Path(home) or root in Path(home).parents))):
            raise ValueError("Expected a project directory, not a private or home root")
        scanner = _Scanner()
        with ExitStack() as stack:
            fd = None
            for path in reversed(root.parents):
                fd = stack.enter_context(scanner.pin_directory(path, fd))
            scanner.check_directories()
            fd = stack.enter_context(scanner.pin_directory(root, fd))
            scanner.check_directories()
            device = root.lstat().st_dev if os.name == "nt" else os.fstat(fd).st_dev
            scanner.collect(root, fd, device)
            scanner.check_directories()
    except (OSError, Skipped, ValueError):
        raise ValueError("Expected a real, readable local project directory without links or traversal") from None
    return scanner.result()


def _locator(doc, match, rule):
    return {"path": doc.path, "line": doc.text.count("\n", 0, match.start()) + 1,
            "rule": rule, "sha256": doc.sha256}


def _finding(criterion, scan):
    expressions = criterion.signals + (criterion.contradiction or ())
    pattern = re.compile("|".join(expressions), re.I | re.ASCII)
    conflicts = {}
    conflict_patterns = [re.compile(expr, re.I | re.ASCII) for expr in criterion.contradiction or ()]
    # Prefer source signals, then path order. Keep at most one hit per file.
    locators, matches = [], 0
    status = None
    for doc in scan.documents:
        match = pattern.search(doc.text)
        if match:
            matches += 1
            item = (0 if doc.kind == "observed" else 1, _locator(doc, match, criterion.id))
            locators.append(item)
            locators.sort(key=lambda hit: (hit[0], hit[1]["path"]))
            del locators[MAX_LOCATORS:]
            if status != "observed":
                status = doc.kind
            for i, expr in enumerate(conflict_patterns):
                if i not in conflicts and (conflict := expr.search(doc.text)):
                    conflicts[i] = _locator(doc, conflict, criterion.id)

    evidence = [locator for _, locator in locators]
    if len(conflicts) == 2:
        status, confidence = "unknown", "low"
        rationale = "Conflicting signals prevent interpretation."
        evidence = sorted(conflicts.values(), key=lambda item: (item["path"], item["line"]))
    elif status:
        confidence = "medium" if status == "observed" else "low"
        rationale = "A bounded static signal was found."
    elif scan.metadata["complete"]:
        status, confidence = "not_found", "low"
        rationale = "No matching signal under this scan policy."
    else:
        status, confidence = "unknown", "low"
        rationale = "No matching signal was seen and the scan omitted potential evidence."
    if not scan.metadata["complete"] and status in {"observed", "declared"}:
        confidence = "low"
    return {
        "id": criterion.id, "dimension": criterion.dimension, "rubric_version": RUBRIC_VERSION,
        "title": criterion.title, "intent": criterion.intent, "signals": list(expressions),
        "status": status, "confidence": confidence, "rationale": rationale,
        "limitations": [criterion.interpretation], "evidence": evidence,
        "omitted_evidence_files": matches - len({point["path"] for point in evidence}),
    }


def evaluate_scan(scan):
    """Build the schema-v1 report without reopening files or resolving paths."""
    findings = [_finding(criterion, scan) for criterion in RUBRIC]
    coverage = {}
    for dimension in sorted({finding["dimension"] for finding in findings}):
        subset = [finding for finding in findings if finding["dimension"] == dimension]
        counts = Counter(finding["status"] for finding in subset)
        coverage[dimension] = {
            "statuses": {status: counts[status] for status in STATUS_MEANINGS},
            "uncertainty": {"unknown_criteria": counts["unknown"], "incomplete_scan": not scan.metadata["complete"],
                            "criteria_with_omitted_locators": sum(row["omitted_evidence_files"] > 0 for row in subset)},
        }
    return {"schema_version": SCHEMA_VERSION, "rubric_version": RUBRIC_VERSION, "analyzer_version": __version__,
            "scan": scan.metadata, "status_meanings": STATUS_MEANINGS, "findings": findings,
            "coverage": coverage, "limitations": list(LIMITATIONS)}


def analyze_project(repo):
    return evaluate_scan(scan_project(repo))


def _pairs(mapping):
    return ", ".join(f"{key}={value}" for key, value in mapping.items())


def render_report(report, fmt="markdown"):
    """Render only report fields; evidence paths use a bounded, safe alphabet."""
    if fmt == "json":
        return json.dumps(report, ensure_ascii=True, indent=2) + "\n"
    if fmt != "markdown":
        raise ValueError("Unknown report format")
    scan = report["scan"]
    lines = ["# Vanguard AI Analyzer", "",
             f"Schema {report['schema_version']} | Rubric {report['rubric_version']} | Analyzer {report['analyzer_version']}",
             "", "## Scan", "", "Bounded scan: " + ("complete within policy" if scan["complete"] else "partial"),
             _pairs({key: value for key, value in scan.items() if isinstance(value, int) and not isinstance(value, bool)}),
             "Limits: " + _pairs(scan["limits"]), "Omissions: " + (_pairs(scan["omissions"]) or "none detected"),
             "", "## Coverage and uncertainty", ""]
    for dimension, summary in report["coverage"].items():
        lines.append(f"- {dimension}: {_pairs(summary['statuses'])}; {_pairs(summary['uncertainty'])}")
    lines.extend(["", "## Status meanings", ""])
    lines.extend(f"- {status}: {meaning}" for status, meaning in report["status_meanings"].items())
    lines.extend(["", "## Findings"])
    for finding in report["findings"]:
        lines.extend(["", f"### {finding['id']}: {finding['title']}",
                      f"{finding['dimension']} / {finding['status']} / confidence: {finding['confidence']}",
                      finding["intent"], finding["rationale"], *finding["limitations"]])
        for item in finding["evidence"]:
            lines.append(f"- `{item['path']}:{item['line']}` (`{item['rule']}`, SHA-256 `{item['sha256']}`)")
        if finding["omitted_evidence_files"]:
            lines.append(f"- Additional matching files omitted: {finding['omitted_evidence_files']}")
    lines.extend(["", "## Limitations", "", *(f"- {limit}" for limit in report["limitations"])])
    return "\n".join(lines) + "\n"
