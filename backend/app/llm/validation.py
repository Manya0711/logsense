"""Checks an LLM draft must pass before it is shown.

1. Shape: JSON that matches `LLMDraft` (lengths, list sizes, no extra keys).
2. Grounding: every number in the draft must appear in the evidence that was sent,
   allowing only for rounding. This catches invented error codes, counts, latencies
   and statistics, which are the most damaging fabrications in incident analysis.
3. Safety: troubleshooting steps must not contain destructive commands. Steps are
   only ever displayed, never executed; this keeps the advice read-only too.
4. Honesty: the score must not be described as a probability or confidence.

Any failure raises `LLMInvalidOutput`, and the caller falls back to the rule engine.
"""

from __future__ import annotations

import json
import re
from decimal import Decimal, InvalidOperation

from pydantic import ValidationError

from app.llm.prompt import LLMDraft
from app.llm.providers import LLMInvalidOutput

# Numbers in the draft: standalone tokens (not the "2" inside "x2" or an id like "u1234").
_NUMBER = re.compile(r"(?<![\w.])\d+(?:,\d{3})*(?:\.\d+)?")
# Numbers in the evidence are extracted liberally (a larger allowed set is the safe side):
# every digit run, so "T15:04:55" contributes 15, 4 and 55.
_EVIDENCE_NUMBER = re.compile(r"\d+(?:\.\d+)?")
# Small integers are used in ordinary prose ("one or two", "step 1", "2 retries").
_FREE_INTEGER_MAX = 10

_DESTRUCTIVE = re.compile(
    r"""(?ix)
    \brm\s+-[a-z]*[rf]       |  # rm -rf / rm -f
    \bdrop\s+(?:table|database|schema|index)\b |
    \btruncate\s+(?:table\s+)?\w |
    \bdelete\s+from\b        |
    \bkill\s+-9\b            |
    \bpkill\b | \bkillall\b  |
    \bmkfs\b | \bdd\s+if=   |
    \bshutdown\b | \breboot\b |
    \bkubectl\s+delete\b     |
    \bdocker\s+(?:rm|rmi|system\s+prune)\b |
    \bgit\s+(?:push\s+--force|reset\s+--hard)\b |
    \bchmod\s+(?:-R\s+)?777\b |
    \bflushall\b | \bflushdb\b
    """
)
_PROBABILITY_CLAIM = re.compile(
    r"(?i)\b(?:probability|likelihood|chance|confidence)\s+(?:of|that|is|was|score)\b[^.]{0,40}\d"
    r"|\b\d+(?:\.\d+)?\s*%\s+(?:probability|likely|chance|confidence|certain)"
    r"|\bscore\b[^.]{0,30}\b(?:means|indicates|implies)\b[^.]{0,20}\d+(?:\.\d+)?\s*%\s+(?:chance|probability)"
)


def parse_draft(text: str) -> LLMDraft:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise LLMInvalidOutput("the answer was not valid JSON") from exc
    try:
        return LLMDraft.model_validate(data)
    except ValidationError as exc:
        first = exc.errors()[0]
        where = ".".join(str(p) for p in first.get("loc", ()))
        raise LLMInvalidOutput(f"the answer did not match the expected format ({where})") from exc


def _to_decimal(token: str) -> Decimal | None:
    cleaned = token.replace(",", "")
    try:
        return Decimal(cleaned)
    except InvalidOperation:
        return None


def _numbers(text: str) -> list[str]:
    return _NUMBER.findall(text)


def _evidence_numbers(evidence_text: str) -> list[Decimal]:
    values = {_to_decimal(t) for t in _EVIDENCE_NUMBER.findall(evidence_text)}
    return [v for v in values if v is not None]


def _grounded(token: str, evidence: list[Decimal]) -> bool:
    value = _to_decimal(token)
    if value is None:
        return True
    if value == value.to_integral_value() and abs(value) <= _FREE_INTEGER_MAX:
        return True
    # A number written with d decimals matches any evidence value that rounds to it.
    exponent = value.as_tuple().exponent
    decimals = -exponent if isinstance(exponent, int) and exponent < 0 else 0
    tolerance = Decimal(5) * Decimal(10) ** (-(decimals + 1))
    return any(abs(candidate - value) <= tolerance for candidate in evidence)


def _draft_texts(draft: LLMDraft) -> list[tuple[str, str]]:
    texts = [
        ("what_happened", draft.what_happened),
        ("why_unusual", draft.why_unusual),
        ("potential_impact", draft.potential_impact),
        ("limitations", draft.limitations),
    ]
    for i, cause in enumerate(draft.possible_causes):
        texts += [(f"possible_causes[{i}].cause", cause.cause), (f"possible_causes[{i}].rationale", cause.rationale)]
    texts += [(f"troubleshooting_steps[{i}]", step) for i, step in enumerate(draft.troubleshooting_steps)]
    return texts


def validate_draft(draft: LLMDraft, evidence_text: str) -> LLMDraft:
    evidence = _evidence_numbers(evidence_text)
    for field, text in _draft_texts(draft):
        for token in _numbers(text):
            if not _grounded(token, evidence):
                raise LLMInvalidOutput(f"'{field}' cites the number {token}, which is not in the log evidence")
        if _PROBABILITY_CLAIM.search(text):
            raise LLMInvalidOutput(f"'{field}' describes the anomaly score as a probability")
    for i, step in enumerate(draft.troubleshooting_steps):
        if _DESTRUCTIVE.search(step):
            raise LLMInvalidOutput(f"troubleshooting step {i + 1} contains a destructive command")
    return draft


def parse_and_validate(text: str, evidence_text: str) -> LLMDraft:
    return validate_draft(parse_draft(text), evidence_text)
