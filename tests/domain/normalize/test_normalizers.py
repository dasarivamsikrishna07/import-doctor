"""Tests for the pure normalizers — canonicalization AND conservative abstention."""

from __future__ import annotations

import pytest

from importdoctor.domain.normalize.normalizers import (
    normalize_currency,
    normalize_date,
    normalize_email,
    normalize_header,
    normalize_internal_whitespace,
    normalize_number,
    normalize_phone,
    normalize_text_case,
)


@pytest.mark.parametrize(
    "value,expected",
    [
        ("  John@Example.COM ", "john@example.com"),
        ("a@b.co", "a@b.co"),
        ("nope", None),  # no @
        ("a@@b.com", None),  # two @
        ("a@bcom", None),  # no dot in domain
        ("a b@x.com", None),  # internal whitespace -> abstain
    ],
)
def test_email(value: str, expected: str | None) -> None:
    assert normalize_email(value) == expected


@pytest.mark.parametrize(
    "value,expected",
    [
        ("(415) 555-0100", "4155550100"),
        ("+1 415-555-0100", "+14155550100"),
        (" 123.456.7890 ", "1234567890"),
        ("call me", None),  # letters
        ("12", None),  # too short
        ("1234567890123456", None),  # too long
    ],
)
def test_phone(value: str, expected: str | None) -> None:
    assert normalize_phone(value) == expected


@pytest.mark.parametrize(
    "value,expected",
    [
        ("2024-01-02", "2024-01-02"),
        ("2024/1/2", "2024-01-02"),
        ("Jan 2, 2024", "2024-01-02"),
        ("2 January 2024", "2024-01-02"),
        ("13/02/2024", "2024-02-13"),  # 13 must be day -> unambiguous
        ("02/13/2024", "2024-02-13"),  # 13 must be day -> month is 02
        ("01/02/2024", None),  # ambiguous (both <= 12)
        ("02/03/24", None),  # 2-digit year
        ("2024-13-01", None),  # invalid month
        ("not a date", None),
    ],
)
def test_date(value: str, expected: str | None) -> None:
    assert normalize_date(value) == expected


@pytest.mark.parametrize(
    "value,expected",
    [
        ("1,234.56", "1234.56"),
        (" 42 ", "42"),
        ("-1,000", "-1000"),
        ("3.14", "3.14"),
        ("1.234,56", None),  # European -> ambiguous
        ("1,5", None),  # ambiguous grouping
        ("abc", None),
    ],
)
def test_number(value: str, expected: str | None) -> None:
    assert normalize_number(value) == expected


@pytest.mark.parametrize(
    "value,expected",
    [
        ("$1,234.56", "1234.56"),
        ("€ 99", "99"),
        ("1234.56", None),  # no symbol -> number's job, not currency
        ("$ abc", None),
    ],
)
def test_currency(value: str, expected: str | None) -> None:
    assert normalize_currency(value) == expected


def test_internal_whitespace() -> None:
    assert normalize_internal_whitespace("  a   b  ") == "a b"
    assert normalize_internal_whitespace("clean") == "clean"


def test_empty_and_edge_abstention() -> None:
    assert normalize_number("") is None
    assert normalize_number("   ") is None
    assert normalize_date("") is None
    assert normalize_currency("") is None
    assert normalize_currency("100€") == "100"  # trailing currency symbol


@pytest.mark.parametrize(
    "value,expected",
    [
        ("JOHN SMITH", "John Smith"),
        ("ACME INC", "Acme Inc"),
        ("McDonald", None),  # has lowercase -> respect intentional casing
        ("iPhone", None),
        ("already title", None),  # has lowercase
        ("123", None),  # no letters
    ],
)
def test_text_case(value: str, expected: str | None) -> None:
    assert normalize_text_case(value) == expected


@pytest.mark.parametrize(
    "value,expected",
    [
        ("first_name", "First Name"),
        ("  EMAIL  ", "Email"),
        ("phone-number", "Phone Number"),
        ("   ", None),
    ],
)
def test_header(value: str, expected: str | None) -> None:
    assert normalize_header(value) == expected


def test_all_normalizers_are_deterministic() -> None:
    from importdoctor.domain.normalize.normalizers import NORMALIZERS

    for fn in NORMALIZERS.values():
        assert fn("  Sample VALUE 1,234 ") == fn("  Sample VALUE 1,234 ")
