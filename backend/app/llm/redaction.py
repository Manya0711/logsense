"""Redaction of sensitive values before log text leaves this server.

Applied to every string sent to an external LLM. It is deliberately conservative:
masking a harmless value is cheap, leaking a credential is not. The placeholders
keep the shape of the message so the model can still reason about it
("password=<REDACTED>" still says a password was present).

Order matters: specific patterns (key=value secrets, JWTs, URLs with credentials)
run before generic ones (long tokens, emails, IPs).
"""

from __future__ import annotations

import ipaddress
import re
from collections.abc import Iterable

# key=value / key: value / "key": "value" where the key names a secret.
_SECRET_KEYS = (
    r"pass(?:word|wd|phrase)?|pwd|secret|token|api[_-]?key|apikey|access[_-]?key|"
    r"private[_-]?key|client[_-]?secret|auth(?:orization)?|session(?:id)?|cookie|signature|"
    r"credentials?"
)
_SECRET_KV = re.compile(
    rf"""(?ix)
    (?P<key>["']?\b(?:[\w.-]*[_.-])?(?:{_SECRET_KEYS})\b["']?)   # key, optionally prefixed (db_password)
    (?P<sep>\s*[:=]\s*|\s+)                                     # separator
    (?P<q>["']?)
    (?P<val>(?:bearer|basic)\s+[^\s"',;]+|[^\s"',;&]+)          # value (incl. "Bearer xyz")
    (?P=q)
    """
)
_BEARER = re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=-]{8,}")
_JWT = re.compile(r"\beyJ[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}\b")
_URL_CREDENTIALS = re.compile(r"(?i)\b([a-z][a-z0-9+.-]*://)[^\s/@:]+:[^\s/@]+@")
_PRIVATE_KEY = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|$)", re.S)
# Well-known credential prefixes (AWS, GitHub, Slack, Stripe, Google, Anthropic, OpenAI ...).
_KNOWN_TOKENS = re.compile(
    r"\b(?:AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{20,}|xox[abpors]-[A-Za-z0-9-]{10,}|"
    r"sk_(?:live|test)_[A-Za-z0-9]{10,}|AIza[0-9A-Za-z_-]{30,}|sk-[A-Za-z0-9_-]{20,})\b"
)
# Long opaque strings: hex >= 32 chars, or base64-ish >= 40 chars with mixed classes.
_LONG_HEX = re.compile(r"\b[0-9a-fA-F]{32,}\b")
_LONG_OPAQUE = re.compile(r"\b(?=[A-Za-z0-9+/_-]*\d)(?=[A-Za-z0-9+/_-]*[A-Za-z])[A-Za-z0-9+/_-]{40,}={0,2}")
_EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_IPV4 = re.compile(r"\b(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)\b")
# IPv6 candidates are confirmed with `ipaddress`, so clock times like 15:04:55 never match.
_IPV6_CANDIDATE = re.compile(r"(?<![\w:.])[0-9A-Fa-f:]{2,39}(?:%\w+)?(?![\w:])")
# 13-19 digit sequences (optionally grouped) that pass the Luhn check: payment cards.
_CARD_CANDIDATE = re.compile(r"\b(?:\d[ -]?){12,18}\d\b")
# Identifiers of people: user=alice, username: "bob", customer_id=123 are kept as a type only.
_USER_KV = re.compile(r"(?i)\b(user(?:name)?|login|customer|account|email)(\s*[:=]\s*)([\"']?)([^\s\"',;&]+)\3")
# "user 3240", "customer #A17", "account id 99812": an ID-like value (contains a digit)
# after the word. Plain words ("user logged in") are left alone.
_USER_ID = re.compile(r"(?i)\b(user|customer|account|member)(\s+(?:id\s+)?#?)([A-Za-z_-]*\d[\w.-]*)\b")


def _luhn_ok(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        n = int(ch)
        if i % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


def _mask_ipv6(match: re.Match[str]) -> str:
    candidate = match.group(0).split("%", 1)[0]
    if candidate.count(":") < 2:
        return match.group(0)
    try:
        ipaddress.IPv6Address(candidate)
    except ValueError:
        return match.group(0)
    return "<IP>"


def _mask_card(match: re.Match[str]) -> str:
    digits = re.sub(r"\D", "", match.group(0))
    return "<CARD>" if 13 <= len(digits) <= 19 and _luhn_ok(digits) else match.group(0)


def _mask_secret_kv(match: re.Match[str]) -> str:
    # Avoid eating placeholders produced by an earlier pass.
    if match.group("val").startswith("<"):
        return match.group(0)
    return f"{match.group('key')}{match.group('sep')}{match.group('q')}<REDACTED>{match.group('q')}"


def _mask_user_kv(match: re.Match[str]) -> str:
    if match.group(4).startswith("<"):
        return match.group(0)
    return f"{match.group(1)}{match.group(2)}{match.group(3)}<USER>{match.group(3)}"


def redact(text: str) -> str:
    """Return `text` with credentials and personal data replaced by placeholders."""
    if not text:
        return text
    out = _PRIVATE_KEY.sub("<PRIVATE_KEY>", text)
    out = _URL_CREDENTIALS.sub(r"\1<CREDENTIALS>@", out)
    out = _JWT.sub("<TOKEN>", out)
    out = _BEARER.sub(lambda m: f"{m.group(1)} <TOKEN>", out)
    out = _SECRET_KV.sub(_mask_secret_kv, out)
    out = _KNOWN_TOKENS.sub("<TOKEN>", out)
    out = _EMAIL.sub("<EMAIL>", out)
    out = _USER_KV.sub(_mask_user_kv, out)
    out = _USER_ID.sub(lambda m: f"{m.group(1)}{m.group(2)}<USER>", out)
    out = _IPV4.sub("<IP>", out)
    out = _IPV6_CANDIDATE.sub(_mask_ipv6, out)
    out = _CARD_CANDIDATE.sub(_mask_card, out)
    out = _LONG_HEX.sub("<HEX>", out)
    out = _LONG_OPAQUE.sub("<TOKEN>", out)
    return out


def redact_all(values: Iterable[str]) -> list[str]:
    return [redact(v) for v in values]
