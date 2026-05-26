from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class RedactionResult:
    text: str
    redactions_applied: bool


SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S),
        "[redacted-private-key]",
    ),
    (re.compile(r"\bglpat-[A-Za-z0-9_-]{20,}\b"), "[redacted-gitlab-token]"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "[redacted-aws-access-key]"),
    (re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{16,}"), "Bearer [redacted]"),
    (re.compile(r"(?im)^(\s*(password|passwd|secret|token|api_key|apikey)\s*[:=]\s*).+$"), r"\1[redacted]"),
    (re.compile(r"(?i)(postgres|mysql|mongodb|redis)://[^\s)\"']+"), "[redacted-connection-string]"),
)


def redact_secrets(text: str) -> RedactionResult:
    output = text
    changed = False
    for pattern, replacement in SECRET_PATTERNS:
        output, count = pattern.subn(replacement, output)
        changed = changed or count > 0
    return RedactionResult(output, changed)
