"""Tests for the pattern and domain-format rules (catalog §2.3)."""

from __future__ import annotations

from collections.abc import Mapping

from importdoctor.domain.models.issue import Issue, Severity
from importdoctor.domain.rules.base import BaseRule, CellUnit, Rule, RuleContext
from importdoctor.domain.types import CellValue
from importdoctor.infrastructure.rules.patterns import (
    CharsetConstraintRule,
    ChecksumRule,
    EmailFormatRule,
    EnumAllowedValuesRule,
    LengthConstraintRule,
    PhoneFormatRule,
    RangeMinMaxRule,
    RegexConstraintRule,
    UrlFormatRule,
)
from tests.fakes.fake_dataset import FakeDataset


def _run(rule: Rule, column: str, value: CellValue, **params: object) -> list[Issue]:
    ctx = RuleContext(dataset=FakeDataset([column], [[value]]), params=params)
    if not rule.applies_to(ctx):
        return []
    return list(rule.evaluate(CellUnit(0, column, value), ctx))


# --- email -------------------------------------------------------------------------------


def test_email_rule_targets_email_columns_by_name() -> None:
    assert _run(EmailFormatRule(), "email", "nope") != []
    assert _run(EmailFormatRule(), "notes", "nope") == []  # free text is not an address


def test_email_rule_accepts_valid_addresses() -> None:
    assert _run(EmailFormatRule(), "email", "alice@example.com") == []


def test_email_rule_offers_a_repair_only_when_it_is_safe() -> None:
    fixable = _run(EmailFormatRule(), "email", "alice @@example.com")
    assert fixable[0].suggested_fix is not None
    assert fixable[0].suggested_fix.preview_value == "alice@example.com"

    hopeless = _run(EmailFormatRule(), "email", "definitely not an address")
    assert hopeless[0].suggested_fix is None  # no confident repair, so none offered


def test_email_rule_never_invents_an_address_by_deleting_an_inner_space() -> None:
    """A space inside the local part is ambiguous, not a formatting slip.

    "radia perlman@example.com" used to be "repaired" to radiaperlman@example.com: a valid,
    deliverable-looking address that nobody has. It could equally be radia.perlman@ or
    r.perlman@, so the tool must flag it rather than guess.
    """
    issues = _run(EmailFormatRule(), "email", "radia perlman@example.com")
    assert issues != []
    assert issues[0].suggested_fix is None


def test_email_rule_can_be_pointed_at_explicit_columns() -> None:
    assert _run(EmailFormatRule(), "contact", "nope", columns=("contact",)) != []


# --- phone / url -------------------------------------------------------------------------


def test_phone_rule_flags_incomplete_numbers() -> None:
    assert _run(PhoneFormatRule(), "phone", "12345") != []
    assert _run(PhoneFormatRule(), "phone", "+1 (555) 123-4567") == []


def test_url_rule_suggests_a_scheme() -> None:
    issues = _run(UrlFormatRule(), "website", "example.com")
    assert issues[0].suggested_fix is not None
    assert issues[0].suggested_fix.preview_value == "https://example.com"


def test_url_rule_accepts_a_full_url() -> None:
    assert _run(UrlFormatRule(), "website", "https://example.com") == []


# --- configured rules --------------------------------------------------------------------


def test_regex_rule_is_inert_without_a_pattern() -> None:
    """An unconfigured constraint must never fire; it has nothing to check against."""
    assert _run(RegexConstraintRule(), "code", "anything") == []


def test_regex_rule_flags_non_matching_values() -> None:
    assert _run(RegexConstraintRule(), "code", "abc", pattern=r"^\d+$") != []
    assert _run(RegexConstraintRule(), "code", "123", pattern=r"^\d+$") == []


def test_invalid_regex_is_a_configuration_problem_not_a_data_problem() -> None:
    """A broken pattern must not be reported against the user's rows."""
    assert _run(RegexConstraintRule(), "code", "abc", pattern="([") == []


def test_enum_rule_flags_values_outside_the_list() -> None:
    assert _run(EnumAllowedValuesRule(), "status", "Unknown", values=("Open", "Closed")) != []
    assert _run(EnumAllowedValuesRule(), "status", "Open", values=("Open", "Closed")) == []


def test_enum_rule_ignores_case_by_default_and_suggests_the_canonical_spelling() -> None:
    assert _run(EnumAllowedValuesRule(), "status", "open", values=("Open",)) == []
    issues = _run(
        EnumAllowedValuesRule(), "status", "open", values=("Open",), case_insensitive=False
    )
    assert issues[0].suggested_fix is not None
    assert issues[0].suggested_fix.preview_value == "Open"


def test_range_rule_flags_both_ends() -> None:
    assert _run(RangeMinMaxRule(), "age", "-5", min=0) != []
    assert _run(RangeMinMaxRule(), "age", "250", max=120) != []
    assert _run(RangeMinMaxRule(), "age", "42", min=0, max=120) == []


def test_range_rule_ignores_values_that_are_not_numbers() -> None:
    assert _run(RangeMinMaxRule(), "age", "unknown", min=0, max=120) == []


def test_length_rule_flags_and_offers_truncation() -> None:
    assert _run(LengthConstraintRule(), "code", "ab", min_len=3) != []
    issues = _run(LengthConstraintRule(), "code", "abcdef", max_len=3)
    assert issues[0].suggested_fix is not None
    assert issues[0].suggested_fix.preview_value == "abc"


def test_charset_rule_flags_characters_a_target_system_cannot_take() -> None:
    assert _run(CharsetConstraintRule(), "name", "José", allowed="ascii") != []
    assert _run(CharsetConstraintRule(), "name", "Jose", allowed="ascii") == []


def test_checksum_rule_needs_explicit_columns() -> None:
    """Checksums are opt-in: guessing which column holds a card number would be reckless."""
    assert _run(ChecksumRule(), "card", "4539578763621487") == []


def test_checksum_rule_flags_a_mistyped_identifier() -> None:
    assert _run(ChecksumRule(), "card", "4539578763621487", columns=("card",)) != []
    assert _run(ChecksumRule(), "card", "4539578763621486", columns=("card",)) == []


# --- shared behaviour --------------------------------------------------------------------


def test_rules_ignore_empty_cells() -> None:
    """Emptiness is completeness's job; a validity rule must not double-report it."""
    for rule in (EmailFormatRule(), PhoneFormatRule(), UrlFormatRule()):
        assert _run(rule, "email", None) == []
        assert _run(rule, "email", "") == []


def test_severities_match_the_catalog() -> None:
    expected: Mapping[type[BaseRule], Severity] = {
        EmailFormatRule: Severity.WARNING,
        PhoneFormatRule: Severity.WARNING,
        UrlFormatRule: Severity.INFO,
        RegexConstraintRule: Severity.ERROR,
        EnumAllowedValuesRule: Severity.ERROR,
        RangeMinMaxRule: Severity.ERROR,
        LengthConstraintRule: Severity.WARNING,
        CharsetConstraintRule: Severity.WARNING,
        ChecksumRule: Severity.ERROR,
    }
    for rule_cls, severity in expected.items():
        assert rule_cls.metadata.default_severity is severity


def test_email_rule_leaves_casing_to_the_casing_rule() -> None:
    """A valid address in odd casing is not a format error; casing.email_lowercase owns that."""
    assert _run(EmailFormatRule(), "email", " Alice@Example.COM ") == []


# --- scoping and unit-type guards --------------------------------------------------------


def test_rules_ignore_non_cell_work_units() -> None:
    """Every rule here is CELL-scoped; a row or column unit must be passed over."""
    from importdoctor.domain.rules.base import RowUnit

    ctx = RuleContext(dataset=FakeDataset(["email"], [["x"]]), params={})
    unit = RowUnit(0, {"email": "nope"})
    for rule in (EmailFormatRule(), PhoneFormatRule(), UrlFormatRule(), CharsetConstraintRule()):
        assert list(rule.evaluate(unit, ctx)) == []


def test_column_scoping_accepts_a_single_string() -> None:
    """`columns` is often typed as one name rather than a list; both must work."""
    assert _run(EmailFormatRule(), "contact", "nope", columns="contact") != []
    assert _run(EmailFormatRule(), "other", "nope", columns="contact") == []


def test_column_scoping_ignores_a_malformed_value() -> None:
    """A non-collection in config must fall back to "all columns", not crash."""
    assert _run(EmailFormatRule(), "email", "nope", columns=123) != []


def test_rules_outside_their_target_columns_stay_quiet() -> None:
    assert _run(PhoneFormatRule(), "notes", "12345") == []
    assert _run(UrlFormatRule(), "notes", "example.com") == []
    assert _run(RegexConstraintRule(), "other", "abc", pattern=r"^\d+$", columns=("code",)) == []
    assert _run(EnumAllowedValuesRule(), "other", "x", values=("a",), columns=("status",)) == []
    assert _run(RangeMinMaxRule(), "other", "5", min=10, columns=("age",)) == []
    assert _run(LengthConstraintRule(), "other", "x", min_len=5, columns=("code",)) == []
    assert _run(CharsetConstraintRule(), "other", "José", columns=("name",)) == []
    assert _run(ChecksumRule(), "other", "123", columns=("card",)) == []


def test_enum_rule_is_inert_without_an_allowed_list() -> None:
    assert _run(EnumAllowedValuesRule(), "status", "anything") == []


def test_range_and_length_rules_are_inert_without_bounds() -> None:
    assert _run(RangeMinMaxRule(), "age", "5") == []
    assert _run(LengthConstraintRule(), "code", "x") == []


def test_charset_rule_handles_an_unknown_encoding_name() -> None:
    """A bad `allowed` value is a config error; report it rather than crashing the run."""
    assert _run(CharsetConstraintRule(), "name", "abc", allowed="not-a-codec") != []


def test_checksum_and_enum_ignore_empty_cells() -> None:
    assert _run(ChecksumRule(), "card", None, columns=("card",)) == []
    assert _run(EnumAllowedValuesRule(), "status", None, values=("a",)) == []
    assert _run(RangeMinMaxRule(), "age", None, min=0) == []
    assert _run(LengthConstraintRule(), "code", None, min_len=1) == []
    assert _run(RegexConstraintRule(), "code", None, pattern=".") == []


def test_phone_and_url_respect_explicit_column_scoping() -> None:
    """With `columns` set, a column outside the list is skipped even if its name hints."""
    assert _run(PhoneFormatRule(), "phone", "123", columns=("mobile",)) == []
    assert _run(UrlFormatRule(), "website", "example.com", columns=("homepage",)) == []


def test_charset_rule_offers_a_transliteration() -> None:
    """The accented form decomposes to a readable ASCII one, so a fix can be offered."""
    issues = _run(CharsetConstraintRule(), "name", "José", allowed="ascii")
    assert issues[0].suggested_fix is not None
    assert issues[0].suggested_fix.preview_value == "Jose"


def test_charset_rule_offers_no_fix_when_nothing_survives() -> None:
    issues = _run(CharsetConstraintRule(), "name", "日本語", allowed="ascii")
    assert issues[0].suggested_fix is None
