"""Pure, deterministic value predicates shared by the validation rules.

Domain code: stdlib only, no I/O, no clock, no locale dependence. Every helper here is a
total function on ``CellValue`` — rules stay small and the tricky parsing lives in one place
where it can be tested directly.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime

from importdoctor.domain.types import CellValue

# A deliberately pragmatic address shape rather than RFC 5322: it accepts what real systems
# accept and rejects what users actually get wrong (spaces, doubled @, missing TLD).
_EMAIL = re.compile(
    r"^[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+"
    r"(?:\.[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+)*"
    r"@(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+"
    r"[A-Za-z]{2,}$"
)

_URL = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*://[^\s/?#]+[^\s]*$")

#: Scientific notation, matched whole so currency codes are not mistaken for exponents.
_SCIENTIFIC = re.compile(r"[+-]?\d+(?:\.\d+)?[eE][+-]?\d+")

# Compiled once. These run once per cell per rule — millions of times on a large file — and
# calling re.sub with a literal pattern pays a cache lookup on every one of them.
_NON_NUMERIC = re.compile(r"[^\d,.\-+]")
_ANY_DIGIT = re.compile(r"\d")
_CLOCK_TIME = re.compile(r"\d{1,2}:\d{2}")
_ISO_DATE_PREFIX = re.compile(r"^\s*\d{4}-\d{2}-\d{2}")
#: A cheap "might this be a date?" gate: starts with digits or a month name, and is short.
_COULD_BE_A_DATE = re.compile(r"^(?:\d{1,4}[-/. ]|\d{8}$|[A-Za-z]{3,9}\.?\s+\d)")
_SEPARATOR_STRIP = re.compile(r"[\s-]")
_NUMERIC_DATE_SHAPE = re.compile(r"^\s*\d{1,4}[-/. ]\d{1,2}[-/. ]\d{1,4}\s*$")
_MONTH_NAME_DATE_SHAPE = re.compile(r"^\s*[A-Za-z]{3,9}\.?\s+\d{1,2},?\s+\d{4}\s*$")
#: ISO 8601, with or without a time part. This is what machines write — a database export or
#: an API dump is almost always "2026-08-03" or "2026-08-03T02:06:25.000" — so it is read
#: directly instead of through strptime. Missing the timestamp form meant the date rules
#: silently skipped whole columns of perfectly good dates.
_ISO_DATE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})(?:[T ]\d{2}:\d{2}(?::\d{2})?(?:\.\d+)?)?")

#: Characters that carry no meaning in a phone number but are freely used as separators.
_PHONE_NOISE = re.compile(r"[\s()\-./]")
_PHONE_SHAPE = re.compile(r"^\+?\d{7,15}$")

#: Zero-width characters that survive copy/paste and corrupt comparisons.
_ZERO_WIDTH = frozenset(chr(cp) for cp in (0x200B, 0x200C, 0x200D, 0x2060, 0xFEFF))
_NON_PRINTABLE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

#: Spaces that render like a plain space but are not one. Written as code points so the
#: source stays unambiguous — these characters are invisible in an editor.
_UNICODE_SPACES = frozenset(
    chr(cp)
    for cp in (
        0x00A0,
        0x1680,
        0x2000,
        0x2001,
        0x2002,
        0x2003,
        0x2004,
        0x2005,
        0x2006,
        0x2007,
        0x2008,
        0x2009,
        0x200A,
        0x202F,
        0x205F,
        0x3000,
    )
)

#: Date formats tried in a fixed order. Order is part of the contract: it decides how an
#: ambiguous value like 01/02/2020 is read, so it must never depend on locale or dict order.
DATE_FORMATS: tuple[str, ...] = (
    "%Y-%m-%d",
    "%Y/%m/%d",
    "%d/%m/%Y",
    "%m/%d/%Y",
    "%d-%m-%Y",
    "%m-%d-%Y",
    "%d.%m.%Y",
    "%Y%m%d",
    "%d %b %Y",
    "%d %B %Y",
    "%b %d, %Y",
    "%B %d, %Y",
    # The comma is optional in practice; without these, "Jan 15 2020" parses as nothing and
    # gets reported as an impossible date, which is worse than not checking it at all.
    "%b %d %Y",
    "%B %d %Y",
)

TIME_FORMATS: tuple[str, ...] = ("%H:%M:%S", "%H:%M", "%I:%M:%S %p", "%I:%M %p")


def as_text(value: CellValue) -> str | None:
    """The value as a non-empty string, or ``None`` when there is nothing to check."""
    if value is None or isinstance(value, bool):
        return None
    text = value if isinstance(value, str) else str(value)
    stripped = text.strip()
    return stripped or None


def is_email(text: str) -> bool:
    return bool(_EMAIL.match(text))


def is_url(text: str) -> bool:
    return bool(_URL.match(text))


def phone_digits(text: str) -> str:
    """The phone number with human separators removed (keeps a leading ``+``)."""
    return _PHONE_NOISE.sub("", text)


def is_phone(text: str) -> bool:
    return bool(_PHONE_SHAPE.match(phone_digits(text)))


def has_non_printable(text: str) -> bool:
    return bool(_NON_PRINTABLE.search(text))


def strip_non_printable(text: str) -> str:
    return _NON_PRINTABLE.sub("", text)


def has_zero_width(text: str) -> bool:
    return any(ch in _ZERO_WIDTH for ch in text)


def strip_zero_width(text: str) -> str:
    return "".join(ch for ch in text if ch not in _ZERO_WIDTH)


def has_unicode_space(text: str) -> bool:
    return any(ch in _UNICODE_SPACES for ch in text)


def replace_unicode_spaces(text: str, replacement: str = " ") -> str:
    return "".join(replacement if ch in _UNICODE_SPACES else ch for ch in text)


def is_nfc_normalized(text: str) -> bool:
    return unicodedata.is_normalized("NFC", text)


#: Latin-1 characters that lead a mis-decoded UTF-8 sequence (C3/C2/C5 ranges).
_MOJIBAKE_LEADS = frozenset(chr(cp) for cp in (0x00C3, 0x00C2, 0x00C5, 0x00A2))


def looks_mojibake(text: str) -> bool:
    """True for text that shows the signature of UTF-8 bytes decoded as Latin-1.

    ``é`` mis-decoded becomes ``Ã©``: a Latin-1 capital in the C3/C5 range followed by another
    high character. Checking the pair avoids flagging legitimate accented text.
    """
    return any(text[i] in _MOJIBAKE_LEADS and ord(text[i + 1]) > 0x7F for i in range(len(text) - 1))


def parse_number(text: str) -> float | None:
    """Parse a number written the way spreadsheets and exports write them.

    Handles thousands separators, currency symbols, percent signs, and accounting negatives
    such as ``(500)``. Returns ``None`` when the text is not a number at all.
    """
    cleaned = text.strip()
    if not cleaned:
        return None
    negative = cleaned.startswith("(") and cleaned.endswith(")")
    if negative:
        cleaned = cleaned[1:-1]
    # Scientific notation is matched whole rather than by keeping "e"/"E" in the strip set,
    # which would turn a currency code like "EUR 50" into the unparseable "E50".
    if _SCIENTIFIC.fullmatch(cleaned.strip()):
        value = float(cleaned)
        return -value if negative else value
    cleaned = _NON_NUMERIC.sub("", cleaned)
    if not cleaned or not _ANY_DIGIT.search(cleaned):
        return None
    cleaned = _unify_decimal_separator(cleaned)
    try:
        number = float(cleaned)
    except ValueError:
        return None
    return -number if negative else number


def _unify_decimal_separator(text: str) -> str:
    """Reduce mixed ``,``/``.`` grouping to a plain dot-decimal number.

    ``1.234,56`` is European and ``1,234.56`` is Anglo; whichever separator appears last is
    the decimal one. A lone separator is grouping when it splits the digits into a 3-group.
    """
    last_comma, last_dot = text.rfind(","), text.rfind(".")
    if last_comma >= 0 and last_dot >= 0:
        if last_comma > last_dot:
            return text.replace(".", "").replace(",", ".")
        return text.replace(",", "")
    if last_comma >= 0:
        tail = text[last_comma + 1 :]
        return text.replace(",", "") if len(tail) == 3 else text.replace(",", ".")
    return text


def is_numeric(text: str) -> bool:
    return parse_number(text) is not None


def parse_date(text: str, formats: tuple[str, ...] = DATE_FORMATS) -> date | None:
    """Parse a date using ``formats`` in order; ``None`` if none match.

    ISO is read directly. ``strptime`` rebuilds a regex and touches the locale on every call,
    and trying fourteen formats against every cell of a date column made it the single largest
    cost in validation — while the format that dominates real exports is the one that needs no
    parsing at all.
    """
    stripped = text.strip()
    if formats is DATE_FORMATS:
        iso = _ISO_DATE.match(stripped)
        if iso is not None:
            try:
                return date(int(iso[1]), int(iso[2]), int(iso[3]))
            except ValueError:
                return None  # shaped like ISO but impossible, e.g. 2023-02-30
        if not _COULD_BE_A_DATE.match(stripped):
            # strptime rebuilds a regex and touches the locale on every call, so asking it
            # fourteen times about a value that cannot be a date is the most expensive way to
            # learn nothing. A free-text column costs one match instead.
            return None
    for fmt in formats:
        try:
            return datetime.strptime(text.strip(), fmt).date()
        except ValueError:
            continue
    return None


def has_time_of_day(text: str) -> bool:
    """Whether the value carries a clock time as well as a date.

    A timestamp is not a mis-spelled date: rewriting it to a date-only format would throw the
    time away, so the normalisation rule leaves those alone rather than offering a fix that
    quietly loses data.
    """
    return bool(_CLOCK_TIME.search(text))


def parse_time_of_day(text: str) -> str | None:
    """Return the canonical ``HH:MM:SS`` form of a time, or ``None``."""
    for fmt in TIME_FORMATS:
        try:
            return datetime.strptime(text.strip(), fmt).time().isoformat()
        except ValueError:
            continue
    return None


def looks_like_date(text: str) -> bool:
    """True when the text is shaped like a date, whether or not it is a real one.

    Used to tell "not a date at all" from "an impossible date" — 2023-02-30 is a data error
    worth reporting, whereas "hello" in a free-text column is not.
    """
    return (
        bool(_NUMERIC_DATE_SHAPE.match(text))
        or bool(_MONTH_NAME_DATE_SHAPE.match(text))
        # An ISO timestamp is date-shaped too, so an impossible one such as
        # 2023-02-30T10:00:00 is a typo worth reporting rather than free text to ignore.
        or bool(_ISO_DATE_PREFIX.match(text))
    )


def luhn_valid(digits: str) -> bool:
    """Luhn checksum, used by payment cards and several national identifiers."""
    stripped = _SEPARATOR_STRIP.sub("", digits)
    if not stripped.isdigit() or len(stripped) < 2:
        return False
    total = 0
    for index, char in enumerate(reversed(stripped)):
        value = int(char)
        if index % 2 == 1:
            value *= 2
            if value > 9:
                value -= 9
        total += value
    return total % 10 == 0
