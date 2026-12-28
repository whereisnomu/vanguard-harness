"""Redact credential-shaped text before it is persisted or shown to a model.

Check commands run with a minimal environment by default, but their output can
still echo a token from a config file, a URL or a literal test fixture. Every
piece of raw output that lands in ``evidence/``, ``state.json`` or a repair
prompt goes through :func:`redact` first.
"""

import os
import re

SENSITIVE_NAME = re.compile(r"(?i)(api[_-]?key|token|secret|password|passwd|credential|auth)")

PATTERNS = (
    (re.compile(r"-----BEGIN [^\r\n]*PRIVATE KEY-----.*?(?:-----END [^\r\n]*PRIVATE KEY-----|\Z)", re.DOTALL),
     "[redacted-private-key]"),
    (re.compile(r'''(?i)(["'](?:api[_ -]?key|access[_ -]?token|password|secret)["']\s*:\s*)'''
                r'''(?:"[^"\r\n]*"|'[^'\r\n]*')'''), r'\1"[redacted]"'),
    (re.compile(r"\b(sk-[A-Za-z0-9_\-]{12,})"), "[redacted-api-key]"),
    (re.compile(r"\b(gh[pousr]_[A-Za-z0-9]{16,})"), "[redacted-github-token]"),
    (re.compile(r"\b(AKIA[0-9A-Z]{16})\b"), "[redacted-aws-key]"),
    (re.compile(r"\b(xox[abprs]-[A-Za-z0-9\-]{10,})"), "[redacted-slack-token]"),
    (re.compile(r"(?i)\b(bearer)\s+([A-Za-z0-9._\-]{16,})"), r"\1 [redacted]"),
    (re.compile(r"(?i)(?<![\w.\-])([\w.\-]*(?:key|token|secret|password)\s*[=:]\s*)([^\s,;\"']{8,})"),
     r"\1[redacted]"),
)


def secrets_from_environ(environ=None, minimum=8):
    """Values whose variable name looks like a credential, longest first."""
    environment = os.environ if environ is None else environ
    values = {value for key, value in environment.items()
              if isinstance(value, str) and len(value) >= minimum and SENSITIVE_NAME.search(key)}
    return sorted(values, key=len, reverse=True)


def redact(text, secrets=()):
    """Replace known secret values and credential shapes; never mutates input."""
    if not isinstance(text, str) or not text:
        return text
    for value in secrets:
        if value:
            text = text.replace(value, "[redacted]")
    for pattern, replacement in PATTERNS:
        text = pattern.sub(replacement, text)
    return text


def redact_argv(argv, secrets=()):
    """Redact known values and values following credential flags."""
    result, hide_next = [], False
    for arg in argv:
        if hide_next:
            result.append("[redacted]")
            hide_next = False
            continue
        flag, separator, _ = arg.partition("=")
        if flag.startswith("-") and SENSITIVE_NAME.search(flag):
            result.append(flag + "=[redacted]" if separator else flag)
            hide_next = not separator
        else:
            result.append(redact(arg, secrets))
    return result


def credential_arguments(argv):
    """Return credential flag values so echoed subprocess output can be redacted."""
    values, take_next = [], False
    for arg in argv:
        if take_next:
            if arg:
                values.append(arg)
            take_next = False
            continue
        flag, separator, value = arg.partition("=")
        if flag.startswith("-") and SENSITIVE_NAME.search(flag):
            if separator and value:
                values.append(value)
            elif not separator:
                take_next = True
    return values
