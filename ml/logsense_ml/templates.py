"""Message templating: mask variable tokens so similar messages share a template.

Masking serves three purposes:
1. Grouping recurring errors ("timeout after 3000ms" == "timeout after 5000ms").
2. Giving TF-IDF a stable vocabulary (Phase 3).
3. Stripping obvious PII/secrets (emails, IPs, tokens) before any text leaves
   the system, e.g. to an LLM provider (Phase 5).
"""

from __future__ import annotations

import hashlib
import re

# Order matters: more specific patterns first so their digits are not
# swallowed by the generic number rule.
_MASKS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "<EMAIL>"),
    (re.compile(r"https?://\S+"), "<URL>"),
    (
        re.compile(
            r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"
        ),
        "<UUID>",
    ),
    (re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}(?::\d+)?\b"), "<IP>"),
    (re.compile(r"(?i)\b(?:bearer|token|api[_-]?key|password|secret)[=: ]+\S+"), "<SECRET>"),
    (re.compile(r"\b0x[0-9a-fA-F]+\b"), "<HEX>"),
    (re.compile(r"\b[0-9a-fA-F]{16,}\b"), "<HEX>"),
    (re.compile(r"'[^']*'|\"[^\"]*\""), "<STR>"),
    (re.compile(r"(?<!\w)\d+(?:\.\d+)?(?:ms|s|MB|GB|KB|%)?(?![A-Za-z0-9])"), "<NUM>"),
    # Identifiers mixing letters and digits (u1234, c42, pod7f9) -> <ID>.
    (re.compile(r"\b(?=\w*\d)(?=\w*[A-Za-z])\w+\b"), "<ID>"),
]

_WHITESPACE = re.compile(r"\s+")


def to_template(message: str) -> str:
    """Return the message with variable parts replaced by placeholder tokens."""
    text = message
    for pattern, token in _MASKS:
        text = pattern.sub(token, text)
    return _WHITESPACE.sub(" ", text).strip()


def template_hash(template: str) -> str:
    """Stable 16-hex-char signature of a template (used for grouping and indexing)."""
    return hashlib.sha1(template.encode("utf-8")).hexdigest()[:16]
