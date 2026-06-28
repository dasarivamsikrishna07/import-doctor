"""Tests for duplicate-detection normalization and composite-key hashing."""

from __future__ import annotations

from importdoctor.domain.models.duplicates import NormalizationOptions
from importdoctor.infrastructure.duplicates.normalize import composite_key, normalize


def test_none_becomes_empty() -> None:
    assert normalize(None, NormalizationOptions()) == ""


def test_trim_collapse_and_casefold() -> None:
    assert normalize("  Alice   Smith ", NormalizationOptions()) == "alice smith"


def test_casefold_can_be_disabled() -> None:
    assert normalize("ABC", NormalizationOptions(casefold=False)) == "ABC"


def test_strip_accents() -> None:
    assert normalize("Café", NormalizationOptions(strip_accents=True)) == "cafe"


def test_strip_punct() -> None:
    assert normalize("a.b,c!", NormalizationOptions(strip_punct=True)) == "abc"


def test_control_chars_removed() -> None:
    assert normalize("a\x00b​c", NormalizationOptions()) == "abc"


def test_type_aware_integral_float() -> None:
    assert normalize(1.0, NormalizationOptions()) == "1"
    assert normalize(1.5, NormalizationOptions()) == "1.5"


def test_type_aware_can_be_disabled() -> None:
    assert normalize(1.0, NormalizationOptions(type_aware=False)) == "1.0"


def test_trim_and_collapse_can_be_disabled() -> None:
    opts = NormalizationOptions(trim=False, collapse_ws=False, casefold=False)
    assert normalize("  A  B  ", opts) == "  A  B  "


def test_composite_key_is_deterministic_and_distinct() -> None:
    a = composite_key(["alice", "smith"])
    b = composite_key(["alice", "smith"])
    c = composite_key(["alice", "jones"])
    assert a == b
    assert a != c
    assert isinstance(a, bytes) and len(a) == 16


def test_composite_key_separator_avoids_collision() -> None:
    # ["ab", "c"] must not collide with ["a", "bc"].
    assert composite_key(["ab", "c"]) != composite_key(["a", "bc"])
