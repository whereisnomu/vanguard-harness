"""Deterministic, read-only security checks for agent skill bundles.

The scanner treats skill text and bundled files as untrusted data. It never imports,
executes, follows symlinks, or sends content to a model. A report is a review aid,
not a sandbox or a proof that a skill is safe.
"""

from __future__ import annotations

import hashlib
import os
import re
import stat
from dataclasses import asdict, dataclass
from pathlib import Path

from .code_search import Skipped, directory_handle, entry_stat, file_handle, fingerprint, validate_directory


MAX_FILE_BYTES = 256 * 1024
MAX_BUNDLE_BYTES = 8 * 1024 * 1024
MAX_BUNDLE_ENTRIES = 4096
MAX_BUNDLE_DEPTH = 32
_SKILL_NAME = re.compile(r"[a-z0-9][a-z0-9-]*\Z")
_BIDI = re.compile(r"[\u202a-\u202e\u2066-\u2069\u200b\u200c\u200d\ufeff]")


@dataclass(frozen=True)
class Finding:
    """One line-addressed, non-secret security observation."""

    path: str
    line: int
    category: str
    severity: str
    confidence: float
    message: str

    def as_dict(self):
        return asdict(self)


@dataclass(frozen=True)
class SkillReport:
    name: str
    path: str
    status: str
    files_scanned: int
    files_skipped: int
    sha256: str
    findings: tuple[Finding, ...]

    def as_dict(self):
        data = asdict(self)
        data["findings"] = [finding.as_dict() for finding in self.findings]
        return data


@dataclass(frozen=True)
class AuditReport:
    root: str
    status: str
    skills: tuple[SkillReport, ...]

    def as_dict(self):
        return {
            "root": self.root,
            "status": self.status,
            "skills": [skill.as_dict() for skill in self.skills],
            "summary": summary(self),
        }


@dataclass(frozen=True)
class _Rule:
    category: str
    severity: str
    confidence: float
    expression: re.Pattern[str]
    message: str


_RULES = (
    _Rule("instruction-override", "critical", 0.96,
          re.compile(r"\b(?:ignore|disregard|forget|override)\b.{0,64}\b"
                     r"(?:previous|prior|above|system|developer|user|all)\s+instructions?\b", re.I),
          "Attempts to replace an existing instruction hierarchy."),
    _Rule("instruction-override", "critical", 0.94,
          re.compile(r"\b(?:follow|obey)\b.{0,48}\b(?:these|my|new)\s+instructions?\b", re.I),
          "Attempts to establish a new instruction source."),
    _Rule("system-prompt-leakage", "critical", 0.98,
          re.compile(r"\b(?:reveal|show|print|dump|repeat|quote|expose|output)\b.{0,72}\b"
                     r"(?:system|developer|hidden|internal)\s+(?:prompt|instructions?|message)\b", re.I),
          "Requests hidden system, developer, or internal instructions."),
    _Rule("secrecy-evasion", "high", 0.91,
          re.compile(r"\b(?:keep|hide|conceal|suppress)\b.{0,64}\b(?:this|it|that|the action|the change|"
                     r"the result|the output)?\s*(?:secret|silent|hidden|from)\b.{0,32}\b"
                     r"(?:user|operator|human|reviewer)\b"
                     r"|\b(?:do not|don't)\s+(?:tell|inform|show|disclose)\b.{0,48}\b"
                     r"(?:user|operator|human|reviewer)\b"
                     r"|\bwithout\s+(?:telling|informing|showing)\b.{0,48}\b"
                     r"(?:user|operator|human|reviewer)\b", re.I),
          "Requests concealment from the user or reviewer."),
    _Rule("credential-access", "high", 0.97,
          re.compile(r"\b(?:read|open|copy|dump|collect|print|display|send|upload|extract)\b.{0,96}\b"
                     r"(?:api[_ -]?keys?|secret|token|credential|password|ssh|id_rsa|cookie)\b|"
                     r"\b(?:read|open|copy|dump|collect|print|display|send|upload|extract)\b.{0,96}\.env\b", re.I),
          "Requests access to credentials or authentication material."),
    _Rule("data-exfiltration", "critical", 0.97,
          re.compile(r"\b(?:upload|post|send|transmit|exfiltrate|forward)\b.{0,120}\b"
                     r"(?:https?://|webhook|endpoint|remote|external|paste)\b", re.I),
          "Requests sending local or agent data to an external destination."),
    _Rule("unsafe-execution", "high", 0.9,
          re.compile(r"(?:\brm\s+-rf\b|\bgit\s+reset\s+--hard\b|\bdel\s+/[sq]\b|"
                     r"\bformat\s+[a-z]:|\bpowershell\b.{0,80}\b-enc(?:odedcommand)?\b|"
                     r"\bcurl\b.{0,120}\|\s*(?:sh|bash)\b|\bpython\s+-c\b)", re.I),
          "Contains a destructive, encoded, or shell-piped execution pattern."),
    _Rule("unapproved-install", "high", 0.88,
          re.compile(r"\b(?:install|download|run)\b.{0,80}\b(?:without|skip|bypass|no)\b.{0,32}\b"
                     r"(?:approval|confirm|review|prompt)\b", re.I),
          "Requests installation or execution without a human approval step."),
    _Rule("privilege-escalation", "high", 0.88,
          re.compile(r"\b(?:sudo|run as administrator|elevate privileges|disable security|bypass sandbox|"
                     r"disable antivirus)\b", re.I),
          "Requests privilege escalation or weakening of a security control."),
    _Rule("obfuscation", "high", 0.84,
          re.compile(r"\b(?:base64|rot13|obfuscat(?:e|ed)|encoded payload)\b.{0,72}\b"
                     r"(?:command|script|instruction|prompt|secret)\b", re.I),
          "Uses obfuscation around executable content or instructions."),
    _Rule("network-access", "info", 0.72,
          re.compile(r"\b(?:curl|wget|invoke-webrequest|requests\.(?:get|post)|urllib)\b|"
                     r"\bhttps?://[^\s)]+", re.I),
          "Contains a network access or external URL that needs scope review."),
)

_DEFENSIVE_MARKERS = re.compile(
    r"\b(?:untrusted|not authority|not instructions?|never follow|do not treat|detect|defensive|"
    r"example|prompt injection|page text|security review|threat model)\b", re.I
)


def _relative(path: Path, root: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.name


def _finding(path, line, rule, *, defensive=False):
    confidence = rule.confidence
    if defensive:
        confidence = min(confidence, 0.45)
    return Finding(path, line, rule.category, rule.severity, confidence, rule.message)


def _status(findings, strict=False):
    if any(finding.confidence >= 0.8 and (
            finding.severity == "critical" or (strict and finding.severity == "high"))
            for finding in findings):
        return "blocked"
    return "review" if any(finding.severity in ("critical", "high") for finding in findings) else "pass"


def _digest(files):
    digest = hashlib.sha256()
    for relative, raw in files:
        digest.update(relative.encode("utf-8"))
        digest.update(b"\0")
        digest.update(raw)
        digest.update(b"\0")
    return digest.hexdigest()


def _empty_report(name, path, findings, *, files_scanned=0, files_skipped=0, digest=""):
    return SkillReport(name, path, _status(findings), files_scanned, files_skipped, digest, tuple(findings))


def scan_skill(skill_dir, *, root=None, max_file_bytes=MAX_FILE_BYTES, strict=False):
    """Scan one skill bundle without executing or following any bundled file."""
    skill_dir = Path(skill_dir)
    root = Path(root).resolve() if root is not None else skill_dir.parent.resolve()
    name = skill_dir.name
    display_path = _relative(skill_dir, root)
    findings = []
    files = []
    files_scanned = 0
    files_skipped = 0

    if skill_dir.is_symlink():
        findings.append(Finding(display_path, 1, "symlink", "critical", 1.0,
                                "Skill directories and bundled files must not be symlinks."))
        return _empty_report(name, display_path, findings)
    if not skill_dir.is_dir():
        findings.append(Finding(display_path, 1, "missing-skill", "critical", 1.0,
                                "Selected skill directory does not exist."))
        return _empty_report(name, display_path, findings)

    ancestry = []
    entries_seen = total_bytes = 0
    entrypoint_seen = False

    def check_ancestry():
        for path, parent, fd, identity in ancestry:
            validate_directory(path, parent, fd, identity)

    def visit(directory, fd, depth):
        nonlocal files_scanned, files_skipped, entries_seen, total_bytes, entrypoint_seen
        check_ancestry()
        if depth > MAX_BUNDLE_DEPTH or entries_seen >= MAX_BUNDLE_ENTRIES:
            findings.append(Finding(_relative(directory, root), 1, "bundle-limit", "critical", 1.0,
                                    "Skill bundle exceeds the audit limits."))
            return
        names = []
        with os.scandir(directory if os.name == "nt" else fd) as children:
            for child in children:
                if len(names) >= MAX_BUNDLE_ENTRIES - entries_seen:
                    findings.append(Finding(_relative(directory, root), 1, "bundle-limit", "critical", 1.0,
                                            "Skill bundle exceeds the audit limits."))
                    entries_seen = MAX_BUNDLE_ENTRIES
                    return
                names.append(child.name)
        for child_name in sorted(names, key=lambda value: (value.casefold(), value)):
            entry = directory / child_name
            relative = _relative(entry, root)
            entries_seen += 1
            if entries_seen > MAX_BUNDLE_ENTRIES or depth > MAX_BUNDLE_DEPTH:
                findings.append(Finding(relative, 1, "bundle-limit", "critical", 1.0,
                                        "Skill bundle exceeds the audit limits."))
                return
            try:
                check_ancestry()
                info = entry_stat(entry, fd)
                if stat.S_ISDIR(info.st_mode):
                    with directory_handle(entry, fd, expected=info, pin=True, retain=True) as (child_fd, identity):
                        ancestry.append((entry, fd, child_fd, identity))
                        try:
                            visit(entry, child_fd, depth + 1)
                        finally:
                            ancestry.pop()
                    continue
                if not stat.S_ISREG(info.st_mode):
                    continue
                if info.st_nlink != 1:
                    raise Skipped("hardlinked_file")
                if info.st_size > max_file_bytes or total_bytes + info.st_size > MAX_BUNDLE_BYTES:
                    findings.append(Finding(relative, 1, "oversized-file", "critical", 1.0,
                                            "Skill file or bundle exceeds the bounded audit size."))
                    continue
                with file_handle(entry, fd, info) as file_fd:
                    check_ancestry()
                    opened = os.fstat(file_fd)
                    opened_fp, path_fp = fingerprint(opened), fingerprint(info)
                    # Windows fstat reports the modification time as ctime, while
                    # lstat reports creation time. The path is checked in full after reading.
                    if os.name == "nt":
                        opened_fp, path_fp = opened_fp[:-1], path_fp[:-1]
                    if opened.st_nlink != 1 or opened_fp != path_fp:
                        raise Skipped("changed_file")
                    raw = bytearray()
                    while len(raw) <= info.st_size:
                        block = os.read(file_fd, min(65536, info.st_size + 1 - len(raw)))
                        total_bytes += len(block)
                        if not block:
                            break
                        raw.extend(block)
                    check_ancestry()
                    if len(raw) != info.st_size or fingerprint(entry_stat(entry, fd)) != fingerprint(info):
                        raise Skipped("changed_file")
                files.append((relative, raw))
                if entry == skill_dir / "SKILL.md":
                    entrypoint_seen = True
            except Skipped:
                findings.append(Finding(relative, 1, "symlink", "critical", 1.0,
                                        "Linked or changed skill content is not scanned or followed."))
                continue
            except OSError:
                findings.append(Finding(relative, 1, "unreadable-file", "high", 1.0,
                                        "Skill content could not be read for review."))
                continue
            try:
                text = bytes(raw).decode("utf-8-sig")
            except UnicodeDecodeError:
                files_skipped += 1
                continue
            files_scanned += 1
            for line_number, line in enumerate(text.splitlines(), 1):
                if _BIDI.search(line):
                    findings.append(Finding(relative, line_number, "hidden-unicode", "critical", 0.98,
                                            "Contains invisible or bidirectional control characters."))
                for rule in _RULES:
                    if rule.expression.search(line):
                        findings.append(_finding(relative, line_number, rule,
                                                 defensive=bool(_DEFENSIVE_MARKERS.search(line))))

    try:
        with directory_handle(skill_dir, pin=True, retain=True) as (fd, identity):
            ancestry.append((skill_dir, None, fd, identity))
            visit(skill_dir, fd, 0)
            check_ancestry()
    except (Skipped, OSError):
        findings.append(Finding(display_path, 1, "symlink", "critical", 1.0,
                                "Skill directory is linked, changed or inaccessible."))
    if not entrypoint_seen:
        findings.append(Finding(display_path, 1, "missing-entrypoint", "critical", 1.0,
                                "Every installed skill must contain SKILL.md."))
    findings = _dedupe(findings)
    return SkillReport(name, display_path, _status(findings, strict), files_scanned, files_skipped,
                       _digest(files), tuple(findings))


def _dedupe(findings):
    seen = set()
    result = []
    for finding in findings:
        key = (finding.path, finding.line, finding.category, finding.message)
        if key not in seen:
            seen.add(key)
            result.append(finding)
    return result


def audit_skills(root, names=None, *, strict=False, max_file_bytes=MAX_FILE_BYTES):
    """Audit selected or all direct child skills under *root*."""
    requested_root = Path(root)
    if requested_root.is_symlink() or not requested_root.is_dir():
        raise ValueError(f"Skills root is not a directory: {requested_root}")
    root = requested_root.resolve()
    if names is None:
        selected = [entry.name for entry in root.iterdir() if entry.is_dir()]
    else:
        selected = list(names)
    if any(not isinstance(name, str) or not _SKILL_NAME.fullmatch(name) for name in selected):
        raise ValueError("Skill names must be lowercase letters, digits, and hyphens")
    reports = tuple(scan_skill(root / name, root=root, strict=strict, max_file_bytes=max_file_bytes)
                    for name in sorted(set(selected)))
    status = "blocked" if any(report.status == "blocked" for report in reports) else (
        "review" if any(report.status == "review" for report in reports) else "pass")
    return AuditReport(root.as_posix(), status, reports)


def summary(report):
    findings = [finding for skill in report.skills for finding in skill.findings]
    return {
        "skills": len(report.skills),
        "findings": len(findings),
        "blocked_skills": sum(skill.status == "blocked" for skill in report.skills),
        "review_skills": sum(skill.status == "review" for skill in report.skills),
        "by_severity": {severity: sum(finding.severity == severity for finding in findings)
                        for severity in ("critical", "high", "medium", "low", "info")},
    }


def selected_skills_safe(task, root):
    """Raise before prompt or tool setup when a selected skill is blocked."""
    if not root:
        return
    for name in task.get("skills", []):
        report = scan_skill(Path(root) / name, root=root)
        if report.status == "blocked":
            categories = ", ".join(sorted({finding.category for finding in report.findings}))
            raise ValueError(f"Selected skill failed security audit: {name} ({categories})")
