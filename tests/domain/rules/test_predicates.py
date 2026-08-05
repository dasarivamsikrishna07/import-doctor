"""Tests for the shared value predicates.

These are the parsing decisions every validity rule depends on, so they are tested directly
rather than only through the rules that use them.
"""

from __future__ import annotations

import pytest

from importdoctor.domain.rules import predicates as p


@pytest.mark.parametrize(
    "value",
    [
        "alice@example.com",
        "first.last@sub.domain.co.uk",
        "a+tag@example.io",
        "x@e.co",
    ],
)
def test_accepts_real_addresses(value: str) -> None:
    assert p.is_email(value) is True


@pytest.mark.parametrize(
    "value",
    [
        "not-an-email",
        "a@@b.com",
        "a b@example.com",
        "@example.com",
        "alice@",
        "alice@example",  # no TLD
        "alice@.com",
    ],
)
def test_rejects_addresses_people_actually_mistype(value: str) -> None:
    assert p.is_email(value) is False


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("+1 (555) 123-4567", True),
        ("020 7946 0958", True),
        ("555.123.4567", True),
        ("12345", False),  # too short to be a phone number
        ("+1234567890123456789", False),  # too long
        ("call me", False),
    ],
)
def test_phone_shape(value: str, expected: bool) -> None:
    assert p.is_phone(value) is expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("1,234.56", 1234.56),
        ("1.234,56", 1234.56),  # European grouping
        ("$1,200.00", 1200.0),
        ("EUR 50", 50.0),
        ("(500)", -500.0),  # accounting negative
        ("1 234", 1234.0),
        ("42", 42.0),
        ("-3.5", -3.5),
        ("1,5", 1.5),  # a lone comma with 1 decimal digit is a decimal separator
        ("1,500", 1500.0),  # a lone comma with 3 digits is grouping
    ],
)
def test_parse_number_handles_export_conventions(value: str, expected: float) -> None:
    assert p.parse_number(value) == pytest.approx(expected)


@pytest.mark.parametrize("value", ["", "abc", "n/a", "-"])
def test_parse_number_rejects_non_numbers(value: str) -> None:
    assert p.parse_number(value) is None


@pytest.mark.parametrize(
    ("value", "iso"),
    [
        ("2020-01-15", "2020-01-15"),
        ("15/01/2020", "2020-01-15"),
        ("Jan 15, 2020", "2020-01-15"),
        ("15 January 2020", "2020-01-15"),
        ("20200115", "2020-01-15"),
    ],
)
def test_parse_date_reads_common_formats(value: str, iso: str) -> None:
    parsed = p.parse_date(value)
    assert parsed is not None
    assert parsed.isoformat() == iso


@pytest.mark.parametrize("value", ["2023-02-30", "13/13/2020", "not a date"])
def test_parse_date_rejects_impossible_dates(value: str) -> None:
    assert p.parse_date(value) is None


def test_date_format_order_is_fixed() -> None:
    """Ambiguous values must resolve the same way on every machine and every run."""
    parsed = p.parse_date("01/02/2020")
    assert parsed is not None
    assert parsed.isoformat() == "2020-02-01"  # %d/%m/%Y precedes %m/%d/%Y


def test_looks_like_date_separates_typos_from_free_text() -> None:
    assert p.looks_like_date("2023-02-30") is True  # shaped like a date, but impossible
    assert p.looks_like_date("hello world") is False


@pytest.mark.parametrize(
    ("value", "expected"),
    [("4539578763621486", True), ("4539578763621487", False), ("79927398713", True), ("x", False)],
)
def test_luhn(value: str, expected: bool) -> None:
    assert p.luhn_valid(value) is expected


def test_zero_width_detection_and_removal() -> None:
    dirty = "a" + chr(0x200B) + "b" + chr(0xFEFF)  # zero-width, invisible
    assert p.has_zero_width(dirty) is True
    assert p.strip_zero_width(dirty) == "ab"


def test_unicode_space_detection_and_replacement() -> None:
    dirty = "a" + chr(0x00A0) + "b"  # NBSP, invisible in an editor
    assert p.has_unicode_space(dirty) is True
    assert p.replace_unicode_spaces(dirty) == "a b"


def test_non_printable_detection_and_removal() -> None:
    dirty = "a\x00b\x1f"
    assert p.has_non_printable(dirty) is True
    assert p.strip_non_printable(dirty) == "ab"


def test_mojibake_detection() -> None:
    assert p.looks_mojibake("CafÃ©") is True
    assert p.looks_mojibake("Café") is False  # correctly decoded text is not flagged


def test_as_text_ignores_empty_and_booleans() -> None:
    assert p.as_text(None) is None
    assert p.as_text("   ") is None
    assert p.as_text(True) is None  # a boolean is not text to be pattern-checked
    assert p.as_text(42) == "42"


def test_time_of_day_canonicalizes() -> None:
    assert p.parse_time_of_day("9:05 AM") == "09:05:00"
    assert p.parse_time_of_day("21:05") == "21:05:00"
    assert p.parse_time_of_day("nope") is None


def test_url_requires_a_scheme() -> None:
    assert p.is_url("https://example.com/x") is True
    assert p.is_url("example.com") is False


def test_nfc_normalization_check() -> None:
    assert p.is_nfc_normalized("é") is True
    assert p.is_nfc_normalized("é") is False  # decomposed form


@pytest.mark.parametrize(
    ("value", "expected"),
    [("1.23E+11", 1.23e11), ("2e3", 2000.0), ("-1.5E-2", -0.015)],
)
def test_parse_number_keeps_scientific_notation(value: str, expected: float) -> None:
    """Long IDs and exports arrive in scientific notation; it must not be mangled."""
    assert p.parse_number(value) == pytest.approx(expected)


def test_parse_date_respects_a_caller_supplied_format_list() -> None:
    assert p.parse_date("2020-01-15", formats=("%d/%m/%Y",)) is None


def test_luhn_rejects_a_single_digit() -> None:
    assert p.luhn_valid("5") is False


def test_parse_time_of_day_rejects_an_out_of_range_time() -> None:
    """A value shaped like a time but impossible must not raise out of the parser."""
    assert p.parse_time_of_day("25:99") is None


def test_is_numeric_matches_parse_number() -> None:
    assert p.is_numeric("1,234.56") is True
    assert p.is_numeric("hello") is False


@pytest.mark.parametrize("value", ["Jan 15 2020", "January 15 2020", "Jan 15, 2020"])
def test_month_name_dates_parse_with_or_without_a_comma(value: str) -> None:
    """Real exports omit the comma; treating those as unparseable reported valid dates as typos."""
    parsed = p.parse_date(value)
    assert parsed is not None
    assert parsed.isoformat() == "2020-01-15"


@pytest.mark.parametrize(
    "value",
    [
        "2026-08-03T02:06:25.000",
        "2026-08-03T02:06:25",
        "2026-08-03T02:06",
        "2026-08-03 02:06:25",
        "2026-08-03",
    ],
)
def test_iso_timestamps_parse_as_their_date(value: str) -> None:
    """Database and API exports write timestamps, not bare dates.

    Missing this shape made every date rule silently skip such a column while still paying to
    try fourteen formats against every value in it.
    """
    parsed = p.parse_date(value)
    assert parsed is not None
    assert parsed.isoformat() == "2026-08-03"


def test_an_impossible_iso_date_is_still_rejected() -> None:
    assert p.parse_date("2023-02-30T10:00:00") is None


@pytest.mark.parametrize("value", ["hello world", "Blocked Driveway", "NYPD", ""])
def test_free_text_is_rejected_without_trying_every_format(value: str) -> None:
    assert p.parse_date(value) is None


def test_the_date_gate_does_not_reject_supported_formats() -> None:
    """The cheap pre-check must never turn a parseable date into an unparseable one."""
    for value in ("15/01/2020", "01-02-2020", "20200115", "Jan 15 2020", "15 January 2020"):
        assert p.parse_date(value) is not None, value
