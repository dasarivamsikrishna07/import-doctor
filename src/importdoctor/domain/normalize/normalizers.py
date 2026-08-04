"""Pure, deterministic value normalizers.

Each normalizer is a ``str -> str | None`` function that returns the **canonical** form of a value,
or ``None`` to *abstain* when the value is ambiguous or unrecognized. Abstaining is the core safety
property: we never silently change data we cannot confidently canonicalize (e.g. ``01/02/2024`` is
month/day-ambiguous, so the date normalizer returns ``None``). Stdlib only; no I/O, no clock, no
locale — fully deterministic (ADR-001).
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import date

Normalizer = Callable[[str], str | None]

_CURRENCY_SYMBOLS = "$€£¥₹¢"
_WS = re.compile(r"\s+")
_PLAIN_NUMBER = re.compile(r"-?\d+(\.\d+)?")
_US_GROUPED = re.compile(r"-?\d{1,3}(,\d{3})+(\.\d+)?")
_PHONE_ALLOWED = re.compile(r"[+\d\s().\-]+")

_MONTHS: dict[str, int] = {
    "jan": 1,
    "january": 1,
    "feb": 2,
    "february": 2,
    "mar": 3,
    "march": 3,
    "apr": 4,
    "april": 4,
    "may": 5,
    "jun": 6,
    "june": 6,
    "jul": 7,
    "july": 7,
    "aug": 8,
    "august": 8,
    "sep": 9,
    "sept": 9,
    "september": 9,
    "oct": 10,
    "october": 10,
    "nov": 11,
    "november": 11,
    "dec": 12,
    "december": 12,
}


def normalize_email(value: str) -> str | None:
    """Trim + lowercase a single plausible email; abstain otherwise."""
    v = value.strip()
    if v.count("@") != 1:
        return None
    local, _, domain = v.partition("@")
    if not local or "." not in domain or domain.startswith(".") or domain.endswith("."):
        return None
    if any(ch.isspace() for ch in v):
        return None
    return v.lower()


def normalize_phone(value: str) -> str | None:
    """Strip formatting to digits with an optional leading ``+`` (7-15 digits); abstain otherwise.

    Never invents a country code — this only removes spaces/dashes/parens/dots.
    """
    v = value.strip()
    if not v or not _PHONE_ALLOWED.fullmatch(v):
        return None
    plus = v.lstrip().startswith("+")
    digits = re.sub(r"\D", "", v)
    if not 7 <= len(digits) <= 15:
        return None
    return f"+{digits}" if plus else digits


def normalize_number(value: str) -> str | None:
    """Trim and strip US-style thousands separators; abstain on ambiguous/European grouping."""
    v = value.strip()
    if not v:
        return None
    if _PLAIN_NUMBER.fullmatch(v):
        return v
    if _US_GROUPED.fullmatch(v):
        return v.replace(",", "")
    return None


def normalize_currency(value: str) -> str | None:
    """Strip a leading/trailing currency symbol, then number-normalize; abstain if no symbol."""
    v = value.strip()
    core = v
    if core[:1] in _CURRENCY_SYMBOLS:
        core = core[1:].strip()
    if core[-1:] in _CURRENCY_SYMBOLS:
        core = core[:-1].strip()
    if core == v:  # no currency symbol present — not this normalizer's job
        return None
    return normalize_number(core)


def normalize_internal_whitespace(value: str) -> str | None:
    """Trim and collapse internal whitespace runs to a single space (always safe)."""
    collapsed = _WS.sub(" ", value).strip()
    return collapsed


def normalize_text_case(value: str) -> str | None:
    """Title-case an all-uppercase value; abstain when any lowercase is present."""
    if not any(ch.isalpha() for ch in value):
        return None
    if any(ch.islower() for ch in value):
        return None  # respect intentional casing (McDonald, iPhone, mixed case)
    return re.sub(r"\S+", lambda m: m.group().capitalize(), value)


def normalize_date(value: str) -> str | None:
    """Return ISO ``YYYY-MM-DD`` for a confidently-parseable date; abstain if ambiguous."""
    v = value.strip()
    if not v:
        return None

    m = re.fullmatch(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", v)
    if m:  # year-first is unambiguous
        return _iso(int(m.group(1)), int(m.group(2)), int(m.group(3)))

    m = re.fullmatch(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})", v)
    if m:  # numeric d/m/y — only when day/month is unambiguous
        a, b, year = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if a > 12 and b <= 12:
            return _iso(year, b, a)  # a must be the day
        if b > 12 and a <= 12:
            return _iso(year, a, b)  # b must be the day → a is the month
        return None  # both <= 12 (ambiguous) or both > 12 (invalid)

    m = re.fullmatch(r"([A-Za-z]+)\.?\s+(\d{1,2}),?\s+(\d{4})", v)  # Month D, YYYY
    if m and m.group(1).lower() in _MONTHS:
        return _iso(int(m.group(3)), _MONTHS[m.group(1).lower()], int(m.group(2)))

    m = re.fullmatch(r"(\d{1,2})\s+([A-Za-z]+)\.?,?\s+(\d{4})", v)  # D Month YYYY
    if m and m.group(2).lower() in _MONTHS:
        return _iso(int(m.group(3)), _MONTHS[m.group(2).lower()], int(m.group(1)))

    return None


def normalize_header(name: str) -> str | None:
    """Canonicalize a column header: split on ``_ - space``, collapse, Title Case."""
    words = [w for w in re.split(r"[_\-\s]+", name.strip()) if w]
    if not words:
        return None
    return " ".join(word.capitalize() for word in words)


def _iso(year: int, month: int, day: int) -> str | None:
    try:
        return date(year, month, day).isoformat()
    except ValueError:
        return None


NORMALIZERS: dict[str, Normalizer] = {
    "email": normalize_email,
    "phone": normalize_phone,
    "number": normalize_number,
    "currency": normalize_currency,
    "whitespace_internal": normalize_internal_whitespace,
    "case": normalize_text_case,
    "date": normalize_date,
}
