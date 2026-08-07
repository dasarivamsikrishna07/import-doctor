"""Tests for the date/time (catalog §2.2) and number/currency (§2.1) rule families."""

from __future__ import annotations

import pytest

from importdoctor.application.engine.rule_engine import RuleEngine
from importdoctor.domain.models.issue import Issue, Severity
from importdoctor.domain.rules.base import CellUnit, RuleContext
from importdoctor.infrastructure.rules.dates import (
    DateAmbiguousRule,
    DateFormatRule,
    DateInvalidRule,
    DateRangeSanityRule,
    TimeFormatRule,
    _is_date_column,
)
from importdoctor.infrastructure.rules.numbers import (
    BooleanFormatRule,
    CurrencyCleanupRule,
    LeadingZeroLossRule,
    NumberCleanupRule,
    PrecisionOverflowRule,
    ScientificNotationRule,
)
from tests.fakes.fake_dataset import FakeDataset
from tests.fakes.fake_ports import NeverCancel


def _run(rule: object, column: str, value: object, **params: object) -> list[Issue]:
    ctx = RuleContext(dataset=FakeDataset([column], [[value]]), params=params)
    if not rule.applies_to(ctx):  # type: ignore[attr-defined]
        return []
    return list(rule.evaluate(CellUnit(0, column, value), ctx))  # type: ignore[attr-defined]


def _column_run(rule: object, column: str, values: list[object], **params: object) -> list[Issue]:
    dataset = FakeDataset([column], [[v] for v in values])
    return list(RuleEngine().run(dataset, (rule,), NeverCancel(), {rule.rule_id: params}).issues)  # type: ignore[attr-defined]


# --- dates -------------------------------------------------------------------------------


def test_impossible_dates_are_errors() -> None:
    assert _run(DateInvalidRule(), "signup_date", "2023-02-30") != []
    assert _run(DateInvalidRule(), "signup_date", "13/13/2020") != []
    assert _run(DateInvalidRule(), "signup_date", "2020-01-15") == []


def test_free_text_in_a_date_column_is_not_an_impossible_date() -> None:
    """ "pending" is a different problem from 2023-02-30; only the latter is a typo."""
    assert _run(DateInvalidRule(), "signup_date", "pending") == []


def test_date_columns_are_detected_by_name() -> None:
    assert _run(DateInvalidRule(), "notes", "2023-02-30") == []
    assert _run(DateInvalidRule(), "created_at", "2023-02-30") != []
    assert _run(DateInvalidRule(), "dob", "2023-02-30") != []


def test_date_format_offers_the_normalized_value() -> None:
    issues = _run(DateFormatRule(), "signup_date", "15/01/2020")
    assert issues[0].suggested_fix is not None
    assert issues[0].suggested_fix.preview_value == "2020-01-15"


def test_date_already_in_target_format_is_quiet() -> None:
    assert _run(DateFormatRule(), "signup_date", "2020-01-15") == []


def test_date_format_honours_a_custom_target() -> None:
    issues = _run(DateFormatRule(), "signup_date", "2020-01-15", target_format="%d/%m/%Y")
    assert issues[0].suggested_fix is not None
    assert issues[0].suggested_fix.preview_value == "15/01/2020"


def test_unparseable_dates_are_left_to_the_invalid_rule() -> None:
    assert _run(DateFormatRule(), "signup_date", "2023-02-30") == []


def test_implausible_years_are_flagged() -> None:
    assert _run(DateRangeSanityRule(), "dob", "1850-01-01") != []
    assert _run(DateRangeSanityRule(), "dob", "1990-01-01") == []
    assert _run(DateRangeSanityRule(), "dob", "1850-01-01", min_year=1800) == []


def test_time_format_normalizes_to_24_hour() -> None:
    issues = _run(TimeFormatRule(), "start", "9:05 AM", columns=("start",))
    assert issues[0].suggested_fix is not None
    assert issues[0].suggested_fix.preview_value == "09:05:00"


def test_time_rule_is_opt_in() -> None:
    assert _run(TimeFormatRule(), "start", "9:05 AM") == []


def test_ambiguous_date_column_is_reported_once_for_the_column() -> None:
    """Only a whole-column view can tell an ambiguous column from a merely odd value."""
    issues = _column_run(DateAmbiguousRule(), "order_date", ["03/04/2020", "05/06/2020"])
    assert len(issues) == 1
    assert issues[0].location.column == "order_date"
    assert issues[0].location.row is None


def test_one_unambiguous_value_settles_the_whole_column() -> None:
    """25/12 can only be day-first, so the column is not ambiguous after all."""
    assert _column_run(DateAmbiguousRule(), "order_date", ["03/04/2020", "25/12/2020"]) == []


def test_ambiguity_rule_ignores_non_date_columns() -> None:
    assert _column_run(DateAmbiguousRule(), "notes", ["03/04/2020"]) == []


# --- numbers -----------------------------------------------------------------------------


def test_currency_symbols_are_flagged_with_the_bare_number() -> None:
    issues = _run(CurrencyCleanupRule(), "amount", "$1,200.00")
    assert issues[0].suggested_fix is not None
    # The symbol and separators go; the pence stay. Dropping them left a currency column with
    # mixed precision, since values without separators were never rewritten at all.
    assert issues[0].suggested_fix.preview_value == "1200.00"


def test_currency_codes_are_recognised() -> None:
    issues = _run(CurrencyCleanupRule(), "amount", "EUR 50")
    assert issues[0].suggested_fix is not None
    assert issues[0].suggested_fix.preview_value == "50"


def test_plain_numbers_are_not_currency() -> None:
    assert _run(CurrencyCleanupRule(), "amount", "1200") == []


def test_grouping_separators_are_flagged() -> None:
    issues = _run(NumberCleanupRule(), "amount", "1,234.56")
    assert issues[0].suggested_fix is not None
    assert issues[0].suggested_fix.preview_value == "1234.56"


def test_european_grouping_is_flagged() -> None:
    issues = _run(NumberCleanupRule(), "amount", "1.234,56")
    assert issues[0].suggested_fix is not None
    assert issues[0].suggested_fix.preview_value == "1234.56"


def test_number_cleanup_defers_to_currency_cleanup() -> None:
    """One value must not raise two overlapping issues."""
    assert _run(NumberCleanupRule(), "amount", "$1,234.56") == []


def test_scientific_notation_is_expanded() -> None:
    issues = _run(ScientificNotationRule(), "account_id", "1.23E+11")
    assert issues[0].suggested_fix is not None
    assert issues[0].suggested_fix.preview_value == "123000000000"


def test_precision_overflow_is_opt_in_and_rounds() -> None:
    assert _run(PrecisionOverflowRule(), "amount", "1.23456") == []
    issues = _run(PrecisionOverflowRule(), "amount", "1.23456", max_decimals=2)
    assert issues[0].suggested_fix is not None
    assert issues[0].suggested_fix.preview_value == "1.23"


def test_boolean_normalization_is_opt_in() -> None:
    assert _run(BooleanFormatRule(), "active", "Y") == []
    issues = _run(BooleanFormatRule(), "active", "Y", columns=("active",))
    assert issues[0].suggested_fix is not None
    assert issues[0].suggested_fix.preview_value == "true"


def test_boolean_target_spelling_is_configurable() -> None:
    issues = _run(BooleanFormatRule(), "active", "1", columns=("active",), target="yes/no")
    assert issues[0].suggested_fix is not None
    assert issues[0].suggested_fix.preview_value == "yes"


def test_boolean_rule_ignores_values_that_are_not_booleans() -> None:
    assert _run(BooleanFormatRule(), "active", "maybe", columns=("active",)) == []


def test_leading_zero_loss_needs_both_forms_present() -> None:
    """A mix of padded and bare codes is the evidence; a consistent column is fine."""
    assert _column_run(LeadingZeroLossRule(), "zip", ["01234", "02138"]) == []
    assert _column_run(LeadingZeroLossRule(), "zip", ["1234", "2138"]) == []
    issues = _column_run(LeadingZeroLossRule(), "zip", ["01234", "2138"])
    assert len(issues) == 1
    assert issues[0].location.column == "zip"


def test_severities_match_the_catalog() -> None:
    assert DateInvalidRule.metadata.default_severity is Severity.ERROR
    assert DateFormatRule.metadata.default_severity is Severity.WARNING
    assert DateRangeSanityRule.metadata.default_severity is Severity.INFO
    assert CurrencyCleanupRule.metadata.default_severity is Severity.WARNING
    assert PrecisionOverflowRule.metadata.default_severity is Severity.INFO


# --- guards and scoping ------------------------------------------------------------------


def test_date_rules_ignore_empty_cells_and_non_cell_units() -> None:
    from importdoctor.domain.rules.base import RowUnit

    ctx = RuleContext(dataset=FakeDataset(["signup_date"], [["x"]]), params={})
    row = RowUnit(0, {"signup_date": "2023-02-30"})
    for rule in (DateInvalidRule(), DateFormatRule(), DateRangeSanityRule()):
        assert list(rule.evaluate(row, ctx)) == []
        assert _run(rule, "signup_date", None) == []


def test_number_rules_ignore_empty_cells_and_non_cell_units() -> None:
    from importdoctor.domain.rules.base import RowUnit

    ctx = RuleContext(dataset=FakeDataset(["amount"], [["x"]]), params={})
    row = RowUnit(0, {"amount": "$5"})
    for rule in (CurrencyCleanupRule(), NumberCleanupRule(), ScientificNotationRule()):
        assert list(rule.evaluate(row, ctx)) == []
        assert _run(rule, "amount", None) == []


def test_number_rules_respect_explicit_column_scoping() -> None:
    assert _run(CurrencyCleanupRule(), "notes", "$5", columns=("amount",)) == []
    assert _run(NumberCleanupRule(), "notes", "1,234", columns=("amount",)) == []
    assert _run(ScientificNotationRule(), "notes", "1E+5", columns=("amount",)) == []
    assert (
        _run(PrecisionOverflowRule(), "notes", "1.234", max_decimals=1, columns=("amount",)) == []
    )


def test_date_rules_respect_explicit_column_scoping() -> None:
    assert _run(DateInvalidRule(), "notes", "2023-02-30", columns=("signup_date",)) == []
    assert _run(DateFormatRule(), "notes", "15/01/2020", columns=("signup_date",)) == []
    assert _run(DateRangeSanityRule(), "notes", "1850-01-01", columns=("signup_date",)) == []


def test_currency_and_number_rules_ignore_text() -> None:
    assert _run(CurrencyCleanupRule(), "amount", "$") == []
    assert _run(NumberCleanupRule(), "amount", "hello") == []
    assert _run(ScientificNotationRule(), "amount", "hello") == []


def test_precision_rule_ignores_values_without_decimals() -> None:
    assert _run(PrecisionOverflowRule(), "amount", "5", max_decimals=2) == []
    assert _run(PrecisionOverflowRule(), "amount", "5.1", max_decimals=2) == []
    assert _run(PrecisionOverflowRule(), "amount", "abc", max_decimals=2) == []


def test_time_rule_ignores_unparseable_and_already_canonical_values() -> None:
    assert _run(TimeFormatRule(), "start", "nope", columns=("start",)) == []
    assert _run(TimeFormatRule(), "start", "09:05:00", columns=("start",)) == []
    assert _run(TimeFormatRule(), "start", None, columns=("start",)) == []


def test_ambiguity_rule_skips_values_that_are_not_separated_dates() -> None:
    assert _column_run(DateAmbiguousRule(), "order_date", ["2020", "hello", None]) == []


def test_ambiguity_rule_honours_explicit_columns() -> None:
    issues = _column_run(DateAmbiguousRule(), "notes", ["03/04/2020"], columns=("notes",))
    assert len(issues) == 1


def test_leading_zero_rule_honours_explicit_columns_and_skips_non_digits() -> None:
    assert _column_run(LeadingZeroLossRule(), "zip", ["01234", "2138"], columns=("other",)) == []
    assert _column_run(LeadingZeroLossRule(), "zip", ["0123", "abc", None]) == []


def test_date_range_and_format_skip_unparseable_values() -> None:
    """Only date_invalid speaks about values it cannot parse."""
    assert _run(DateRangeSanityRule(), "signup_date", "2023-02-30") == []
    assert _run(DateFormatRule(), "signup_date", None) == []


def test_time_rule_ignores_non_cell_units() -> None:
    from importdoctor.domain.rules.base import RowUnit

    ctx = RuleContext(dataset=FakeDataset(["start"], [["x"]]), params={"columns": ("start",)})
    assert list(TimeFormatRule().evaluate(RowUnit(0, {"start": "9:05 AM"}), ctx)) == []


def test_ambiguity_rule_skips_non_numeric_date_parts() -> None:
    """A three-part value whose parts are not numbers is not a slash date."""
    assert _column_run(DateAmbiguousRule(), "order_date", ["a/b/c"]) == []


def test_boolean_rule_normalizes_false_tokens() -> None:
    issues = _run(BooleanFormatRule(), "active", "N", columns=("active",))
    assert issues[0].suggested_fix is not None
    assert issues[0].suggested_fix.preview_value == "false"


def test_boolean_rule_is_quiet_when_already_canonical() -> None:
    assert _run(BooleanFormatRule(), "active", "true", columns=("active",)) == []


def test_boolean_rule_ignores_non_cell_units_and_empty_values() -> None:
    from importdoctor.domain.rules.base import RowUnit

    ctx = RuleContext(dataset=FakeDataset(["active"], [["Y"]]), params={"columns": ("active",)})
    assert list(BooleanFormatRule().evaluate(RowUnit(0, {"active": "Y"}), ctx)) == []
    assert _run(BooleanFormatRule(), "active", None, columns=("active",)) == []


def test_precision_rule_ignores_non_cell_units() -> None:
    from importdoctor.domain.rules.base import RowUnit

    ctx = RuleContext(dataset=FakeDataset(["amount"], [["1.234"]]), params={"max_decimals": 1})
    assert list(PrecisionOverflowRule().evaluate(RowUnit(0, {"amount": "1.234"}), ctx)) == []


def test_scientific_and_grouping_rules_ignore_unparseable_lookalikes() -> None:
    assert _run(NumberCleanupRule(), "amount", "1,234,56x") == []
    assert _run(ScientificNotationRule(), "amount", "1.2E") == []


def test_date_format_leaves_timestamps_alone() -> None:
    """Rewriting a timestamp to a date-only target would silently drop the time.

    Losing data is worse than the formatting inconsistency being reported, so the rule stays
    quiet rather than offering a destructive fix.
    """
    assert _run(DateFormatRule(), "created_date", "2026-08-03T02:06:25.000") == []


def test_date_format_still_normalizes_timestamps_to_a_timestamp_target() -> None:
    """When the target keeps the time, there is nothing to lose and the fix is offered."""
    issues = _run(
        DateFormatRule(),
        "created_date",
        "2026-08-03T02:06:25.000",
        target_format="%Y-%m-%d %H:%M:%S",
    )
    assert issues != []


def test_impossible_timestamps_are_still_reported() -> None:
    assert _run(DateInvalidRule(), "created_date", "2023-02-30T10:00:00") != []


# --- which columns the date family looks at ---------------------------------------------------


@pytest.mark.parametrize(
    "column",
    [
        "hire_date",
        "due_date",
        "date_of_birth",
        "updated_at",
        "created",
        "expiry",
        "timestamp",
        "last_contact",  # a CRM date column with no date word in its name
        "last_login",
        "next_review",
    ],
)
def test_date_columns_are_recognised(column: str) -> None:
    assert _is_date_column(column)


@pytest.mark.parametrize(
    "column",
    [
        "last_name",  # the collision that matters: every HR and CRM export has one
        "first_name",
        "full_time",
        "part_time",
        "time_zone",
        "lead_time",
        "vendor",
        "company",
        "annual_value",
        "item_name",
    ],
)
def test_non_date_columns_are_left_alone(column: str) -> None:
    assert not _is_date_column(column)


def test_impossible_date_is_caught_in_a_column_not_named_date() -> None:
    """A CRM "last_contact" column held 2026-13-01 and nothing flagged it."""
    issues = _run(DateInvalidRule(), "last_contact", "2026-13-01")
    assert issues != []
    assert issues[0].severity is Severity.ERROR


# --- cleaned numbers keep the precision the source showed --------------------------------------


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("1,000.00", "1000.00"),  # an accounting column must not lose its pence
        ("5,000.00", "5000.00"),
        ("2.500,00", "2500.00"),  # European decimal comma
        ("1.234,56", "1234.56"),
        ("3,200,000", "3200000"),  # no decimals shown, none invented
        ("12,345", "12345"),
    ],
)
def test_number_cleanup_keeps_the_decimal_places_the_source_had(source: str, expected: str) -> None:
    """ "1,000.00" became "1000" while the "200.00" beside it kept its pence."""
    issues = _run(NumberCleanupRule(), "net_amount", source)
    assert issues[0].suggested_fix is not None
    assert issues[0].suggested_fix.preview_value == expected


def test_currency_cleanup_keeps_the_decimal_places_too() -> None:
    issues = _run(CurrencyCleanupRule(), "salary", "$92,500.00")
    assert issues[0].suggested_fix is not None
    assert issues[0].suggested_fix.preview_value == "92500.00"


# --- currency codes must be currencies ----------------------------------------------------------


@pytest.mark.parametrize(
    "reference",
    [
        "GDS0012345",  # UK government spend transaction number
        "DFE0098765",
        "MOJ0054321",
        "NHS0001",
        "ORD1234",
        "ABC123",
        "GBP0012345",  # a real code, but a leading zero means an identifier not an amount
    ],
)
def test_reference_numbers_are_not_treated_as_money(reference: str) -> None:
    """A spend file offered to rewrite transaction number GDS0012345 as 12345.

    Any three capitals followed by a digit counted as a currency code, so "Fix all" would have
    destroyed the prefix and the leading zeros of the column identifying every row.
    """
    assert _run(CurrencyCleanupRule(), "transaction_number", reference) == []


@pytest.mark.parametrize(
    ("amount", "expected"),
    [
        ("USD 100", "100"),
        ("EUR 50", "50"),
        ("GBP1000", "1000"),
        ("JPY 3200000", "3200000"),
    ],
)
def test_iso_currency_codes_are_still_recognised(amount: str, expected: str) -> None:
    issues = _run(CurrencyCleanupRule(), "amount", amount)
    assert issues != []
    assert issues[0].suggested_fix is not None
    assert issues[0].suggested_fix.preview_value == expected
