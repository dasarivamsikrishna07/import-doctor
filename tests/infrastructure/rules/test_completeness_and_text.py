"""Tests for the completeness (§1) and whitespace/encoding/casing (§4.1, §4.2) families."""

from __future__ import annotations

from importdoctor.application.engine.rule_engine import RuleEngine
from importdoctor.domain.models.issue import Issue, Severity
from importdoctor.domain.rules.base import CellUnit, RowUnit, RuleContext
from importdoctor.infrastructure.rules.completeness import (
    ConditionalRequiredRule,
    NullVsEmptyRule,
    PartialRecordRule,
    PlaceholderNullRule,
    WholeColumnEmptyRule,
    WholeRowEmptyRule,
)
from importdoctor.infrastructure.rules.text_consistency import (
    CasingNormalizeRule,
    CollapseInternalWhitespaceRule,
    EmailLowercaseRule,
    LineBreakInCellRule,
    MojibakeRule,
    NonBreakingSpaceRule,
    UnicodeNormalizeRule,
    ZeroWidthRule,
)
from tests.fakes.fake_dataset import FakeDataset
from tests.fakes.fake_ports import NeverCancel

NBSP = chr(0x00A0)
ZWSP = chr(0x200B)


def _cell(rule: object, column: str, value: object, **params: object) -> list[Issue]:
    ctx = RuleContext(dataset=FakeDataset([column], [[value]]), params=params)
    if not rule.applies_to(ctx):  # type: ignore[attr-defined]
        return []
    return list(rule.evaluate(CellUnit(0, column, value), ctx))  # type: ignore[attr-defined]


def _row(rule: object, values: dict[str, object], **params: object) -> list[Issue]:
    ctx = RuleContext(dataset=FakeDataset(list(values), [list(values.values())]), params=params)
    if not rule.applies_to(ctx):  # type: ignore[attr-defined]
        return []
    return list(rule.evaluate(RowUnit(0, values), ctx))  # type: ignore[attr-defined]


def _column(rule: object, names: list[str], rows: list[list[object]], **params: object):
    dataset = FakeDataset(names, rows)
    return list(RuleEngine().run(dataset, (rule,), NeverCancel(), {rule.rule_id: params}).issues)  # type: ignore[attr-defined]


# --- completeness ------------------------------------------------------------------------


def test_placeholder_tokens_are_flagged() -> None:
    for token in ("N/A", "n/a", "TBD", "--", "unknown"):
        assert _cell(PlaceholderNullRule(), "notes", token) != []
    assert _cell(PlaceholderNullRule(), "notes", "real value") == []


def test_placeholder_offers_to_clear_the_cell() -> None:
    issues = _cell(PlaceholderNullRule(), "notes", "N/A")
    assert issues[0].suggested_fix is not None
    assert issues[0].suggested_fix.preview_value == ""


def test_placeholder_token_list_is_configurable() -> None:
    assert _cell(PlaceholderNullRule(), "notes", "XX", tokens=("xx",)) != []
    assert _cell(PlaceholderNullRule(), "notes", "N/A", tokens=("xx",)) == []


def test_whitespace_only_cells_are_reported_separately_from_empty_ones() -> None:
    assert _cell(NullVsEmptyRule(), "name", "   ") != []
    assert _cell(NullVsEmptyRule(), "name", "") == []  # genuinely empty, not disguised
    assert _cell(NullVsEmptyRule(), "name", "alice") == []


def test_whole_row_empty_needs_every_cell_blank() -> None:
    assert _row(WholeRowEmptyRule(), {"a": None, "b": "  "}) != []
    assert _row(WholeRowEmptyRule(), {"a": None, "b": "x"}) == []
    assert _row(WholeRowEmptyRule(), {}) == []


def test_partial_record_is_opt_in_and_skips_wholly_empty_rows() -> None:
    assert _row(PartialRecordRule(), {"a": "x", "b": None, "c": None}) == []
    assert _row(PartialRecordRule(), {"a": "x", "b": None, "c": None}, min_populated=2) != []
    # a row with nothing at all belongs to whole_row_empty, not here
    assert _row(PartialRecordRule(), {"a": None, "b": None}, min_populated=2) == []


def test_conditional_required_fires_only_on_the_trigger_value() -> None:
    params = {"when_column": "country", "when_value": "US", "require": "state"}
    assert _row(ConditionalRequiredRule(), {"country": "US", "state": ""}, **params) != []
    assert _row(ConditionalRequiredRule(), {"country": "US", "state": "MA"}, **params) == []
    assert _row(ConditionalRequiredRule(), {"country": "FR", "state": ""}, **params) == []


def test_conditional_required_points_at_the_missing_cell() -> None:
    params = {"when_column": "country", "when_value": "US", "require": "state"}
    issue = _row(ConditionalRequiredRule(), {"country": "US", "state": ""}, **params)[0]
    assert issue.location.column == "state"


def test_conditional_required_without_a_trigger_value_means_any_value() -> None:
    params = {"when_column": "country", "require": "state"}
    assert _row(ConditionalRequiredRule(), {"country": "US", "state": ""}, **params) != []
    assert _row(ConditionalRequiredRule(), {"country": "", "state": ""}, **params) == []


def test_conditional_required_is_inert_without_configuration() -> None:
    assert _row(ConditionalRequiredRule(), {"country": "US", "state": ""}) == []


def test_conditional_required_ignores_missing_columns() -> None:
    params = {"when_column": "country", "when_value": "US", "require": "state"}
    assert _row(ConditionalRequiredRule(), {"other": "US"}, **params) == []


def test_whole_column_empty_needs_the_whole_column() -> None:
    assert _column(WholeColumnEmptyRule(), ["a"], [[None], ["  "], [None]]) != []
    assert _column(WholeColumnEmptyRule(), ["a"], [[None], ["x"], [None]]) == []


# --- whitespace / encoding ---------------------------------------------------------------


def test_repeated_spaces_are_collapsed() -> None:
    issues = _cell(CollapseInternalWhitespaceRule(), "name", "John   Smith")
    assert issues[0].suggested_fix is not None
    assert issues[0].suggested_fix.preview_value == "John Smith"
    assert _cell(CollapseInternalWhitespaceRule(), "name", "John Smith") == []


def test_non_breaking_space_is_flagged_and_replaced() -> None:
    issues = _cell(NonBreakingSpaceRule(), "name", f"John{NBSP}Smith")
    assert issues[0].suggested_fix is not None
    assert issues[0].suggested_fix.preview_value == "John Smith"
    assert _cell(NonBreakingSpaceRule(), "name", "John Smith") == []


def test_zero_width_characters_are_removed() -> None:
    issues = _cell(ZeroWidthRule(), "sku", f"AB{ZWSP}12")
    assert issues[0].suggested_fix is not None
    assert issues[0].suggested_fix.preview_value == "AB12"
    assert _cell(ZeroWidthRule(), "sku", "AB12") == []


def test_line_breaks_are_flattened() -> None:
    issues = _cell(LineBreakInCellRule(), "notes", "line1\nline2")
    assert issues[0].suggested_fix is not None
    assert issues[0].suggested_fix.preview_value == "line1 line2"
    assert _cell(LineBreakInCellRule(), "notes", "one line") == []


def test_line_break_replacement_is_configurable() -> None:
    issues = _cell(LineBreakInCellRule(), "notes", "a\nb", replace_with="; ")
    assert issues[0].suggested_fix is not None
    assert issues[0].suggested_fix.preview_value == "a; b"


def test_decomposed_unicode_is_normalized() -> None:
    decomposed = "e" + chr(0x0301)  # e + combining acute
    issues = _cell(UnicodeNormalizeRule(), "name", decomposed)
    assert issues[0].suggested_fix is not None
    assert issues[0].suggested_fix.preview_value == chr(0x00E9)
    assert _cell(UnicodeNormalizeRule(), "name", chr(0x00E9)) == []


def test_unknown_normalization_form_falls_back_to_nfc() -> None:
    decomposed = "e" + chr(0x0301)
    assert _cell(UnicodeNormalizeRule(), "name", decomposed, form="NOPE") != []


def test_mojibake_is_detected_and_repaired() -> None:
    issues = _cell(MojibakeRule(), "city", "MontrÃ©al")
    assert issues[0].suggested_fix is not None
    assert issues[0].suggested_fix.preview_value == "Montréal"
    assert _cell(MojibakeRule(), "city", "Montréal") == []


def test_email_lowercase_targets_email_columns() -> None:
    issues = _cell(EmailLowercaseRule(), "email", "Alice@Example.com")
    assert issues[0].suggested_fix is not None
    assert issues[0].suggested_fix.preview_value == "alice@example.com"
    assert _cell(EmailLowercaseRule(), "email", "alice@example.com") == []
    assert _cell(EmailLowercaseRule(), "notes", "Alice@Example.com") == []


def test_email_lowercase_ignores_values_that_are_not_addresses() -> None:
    assert _cell(EmailLowercaseRule(), "email", "Not An Address") == []


def test_casing_rule_reports_a_column_whose_values_clash() -> None:
    issues = _column(
        CasingNormalizeRule(), ["city"], [["Boston"], ["boston"], ["Denver"]], columns=("city",)
    )
    assert len(issues) == 1
    assert issues[0].location.column == "city"
    assert "Boston" in issues[0].message


def test_casing_rule_is_quiet_when_a_column_is_consistent() -> None:
    assert (
        _column(CasingNormalizeRule(), ["city"], [["Boston"], ["Denver"]], columns=("city",)) == []
    )


def test_casing_rule_is_opt_in() -> None:
    assert _column(CasingNormalizeRule(), ["city"], [["Boston"], ["boston"]]) == []


# --- shared guards -----------------------------------------------------------------------


def test_text_rules_ignore_empty_and_non_cell_units() -> None:
    ctx = RuleContext(dataset=FakeDataset(["a"], [["x"]]), params={})
    row = RowUnit(0, {"a": "x"})
    for rule in (
        CollapseInternalWhitespaceRule(),
        NonBreakingSpaceRule(),
        ZeroWidthRule(),
        LineBreakInCellRule(),
        UnicodeNormalizeRule(),
        MojibakeRule(),
        EmailLowercaseRule(),
    ):
        assert list(rule.evaluate(row, ctx)) == []
        assert _cell(rule, "a", None) == []
        assert _cell(rule, "a", 42) == []


def test_severities_match_the_catalog() -> None:
    assert PlaceholderNullRule.metadata.default_severity is Severity.WARNING
    assert NullVsEmptyRule.metadata.default_severity is Severity.INFO
    assert WholeRowEmptyRule.metadata.default_severity is Severity.WARNING
    assert ConditionalRequiredRule.metadata.default_severity is Severity.ERROR
    assert NonBreakingSpaceRule.metadata.default_severity is Severity.WARNING
    assert MojibakeRule.metadata.default_severity is Severity.WARNING


def test_required_field_rule_guards() -> None:
    from importdoctor.infrastructure.rules.completeness import RequiredFieldRule

    ctx = RuleContext(dataset=FakeDataset(["a"], [["x"]]), params={})
    assert list(RequiredFieldRule().evaluate(RowUnit(0, {"a": ""}), ctx)) == []
    assert _cell(RequiredFieldRule(), "a", "", required_columns="not-a-collection") == []


def test_completeness_cell_rules_ignore_non_cell_units_and_non_text() -> None:
    ctx = RuleContext(dataset=FakeDataset(["a"], [["x"]]), params={})
    row = RowUnit(0, {"a": "N/A"})
    assert list(PlaceholderNullRule().evaluate(row, ctx)) == []
    assert list(NullVsEmptyRule().evaluate(row, ctx)) == []
    assert _cell(PlaceholderNullRule(), "a", 42) == []
    assert _cell(NullVsEmptyRule(), "a", 42) == []


def test_row_rules_ignore_cell_units() -> None:
    ctx = RuleContext(dataset=FakeDataset(["a"], [["x"]]), params={"min_populated": 2})
    cell = CellUnit(0, "a", "x")
    assert list(WholeRowEmptyRule().evaluate(cell, ctx)) == []
    assert list(PartialRecordRule().evaluate(cell, ctx)) == []
    assert list(ConditionalRequiredRule().evaluate(cell, ctx)) == []


def test_partial_record_ignores_an_empty_mapping() -> None:
    assert _row(PartialRecordRule(), {}, min_populated=2) == []


def test_collapse_rule_ignores_leading_and_trailing_space_only() -> None:
    """Trimming is whitespace.trim's job; this rule is about internal runs."""
    assert _cell(CollapseInternalWhitespaceRule(), "name", " John ") == []


def test_mojibake_without_a_safe_repair_offers_none() -> None:
    """Text that does not round-trip cleanly is reported but not auto-fixed."""
    issues = _cell(MojibakeRule(), "city", "Ã" + chr(0x2028))
    assert issues == [] or issues[0].suggested_fix is None


def test_casing_rule_skips_columns_absent_from_the_chunk() -> None:
    assert _column(CasingNormalizeRule(), ["city"], [["Boston"]], columns=("missing",)) == []
