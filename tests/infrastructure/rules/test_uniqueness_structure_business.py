"""Tests for uniqueness (§3), structure/column statistics (§4.3, §5), and business rules."""

from __future__ import annotations

from importdoctor.application.engine.rule_engine import RuleEngine
from importdoctor.domain.models.issue import Issue, Severity
from importdoctor.domain.rules.base import CellUnit, RowUnit, RuleContext
from importdoctor.infrastructure.rules.business import (
    CrossFieldLogicRule,
    ReferentialRule,
    TruncationRule,
    TypeMismatchRule,
    ValueCanonicalizeRule,
)
from importdoctor.infrastructure.rules.structure import (
    DuplicateHeaderRule,
    EmptyHeaderRule,
    NumericOutlierRule,
    RowWidthRule,
    SuspiciousDefaultRule,
    TypePerColumnRule,
)
from importdoctor.infrastructure.rules.uniqueness import (
    ColumnUniqueRule,
    CrossFieldDuplicateRule,
    DuplicateKeyRule,
    DuplicateRowExactRule,
)
from tests.fakes.fake_dataset import FakeDataset
from tests.fakes.fake_ports import NeverCancel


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


def _engine(rule: object, names: list[str], rows: list[list[object]], **params: object):
    dataset = FakeDataset(names, rows)
    return list(RuleEngine().run(dataset, (rule,), NeverCancel(), {rule.rule_id: params}).issues)  # type: ignore[attr-defined]


# --- uniqueness --------------------------------------------------------------------------


def test_unique_column_reports_each_repeated_value_once() -> None:
    issues = _engine(ColumnUniqueRule(), ["id"], [["A"], ["B"], ["A"], ["A"]], columns=("id",))
    assert len(issues) == 1
    assert "3 times" in issues[0].message
    assert issues[0].location.row == 0  # points at the first occurrence


def test_unique_column_spans_chunk_boundaries() -> None:
    dataset = FakeDataset(["id"], [["A"], ["B"], ["A"]])
    report = RuleEngine().run(
        dataset,
        (ColumnUniqueRule(),),
        NeverCancel(),
        {"uniqueness.column_unique": {"columns": ("id",)}},
        chunk_rows=1,
    )
    assert len(report.issues) == 1


def test_unique_column_ignores_empty_cells() -> None:
    """Two blank cells are a completeness problem, not a duplicate key."""
    assert _engine(ColumnUniqueRule(), ["id"], [[None], [""], ["  "]], columns=("id",)) == []


def test_unique_column_can_ignore_case() -> None:
    assert _engine(ColumnUniqueRule(), ["id"], [["a"], ["A"]], columns=("id",)) == []
    assert (
        _engine(ColumnUniqueRule(), ["id"], [["a"], ["A"]], columns=("id",), case_insensitive=True)
        != []
    )


def test_unique_column_is_opt_in() -> None:
    assert _engine(ColumnUniqueRule(), ["id"], [["A"], ["A"]]) == []


def test_composite_key_duplicates_are_found() -> None:
    issues = _engine(
        DuplicateKeyRule(),
        ["first", "last"],
        [["Ada", "Lovelace"], ["Alan", "Turing"], ["ada", "lovelace"]],
        key_columns=("first", "last"),
    )
    assert len(issues) == 1
    assert "2 rows share the same first, last" in issues[0].message


def test_composite_key_can_be_case_sensitive() -> None:
    assert (
        _engine(
            DuplicateKeyRule(),
            ["first", "last"],
            [["Ada", "Lovelace"], ["ada", "lovelace"]],
            key_columns=("first", "last"),
            normalize=False,
        )
        == []
    )


def test_exact_duplicate_rows_are_found_by_default() -> None:
    issues = _engine(DuplicateRowExactRule(), ["a", "b"], [["1", "x"], ["2", "y"], ["1", "x"]])
    assert len(issues) == 1
    assert "appears 2 times" in issues[0].message


def test_exact_duplicate_can_ignore_a_volatile_column() -> None:
    """Two rows differing only by an export timestamp are still the same record."""
    rows = [["1", "09:00"], ["1", "10:00"]]
    assert _engine(DuplicateRowExactRule(), ["id", "exported_at"], rows) == []
    assert (
        _engine(
            DuplicateRowExactRule(), ["id", "exported_at"], rows, ignore_columns=("exported_at",)
        )
        != []
    )


def test_exact_duplicate_ignores_empty_rows() -> None:
    assert _engine(DuplicateRowExactRule(), ["a", "b"], [[None, ""], [None, ""]]) == []


def test_cross_field_duplicate_finds_one_entity_under_two_ids() -> None:
    issues = _engine(
        CrossFieldDuplicateRule(),
        ["id", "email"],
        [["1", "a@x.com"], ["2", "a@x.com"], ["3", "b@x.com"]],
        match_columns=("email",),
        id_column="id",
    )
    assert len(issues) == 1
    assert "2 different id values" in issues[0].message


def test_cross_field_duplicate_is_quiet_when_ids_agree() -> None:
    assert (
        _engine(
            CrossFieldDuplicateRule(),
            ["id", "email"],
            [["1", "a@x.com"], ["1", "a@x.com"]],
            match_columns=("email",),
            id_column="id",
        )
        == []
    )


def test_cross_field_duplicate_needs_its_id_column_present() -> None:
    assert (
        _engine(
            CrossFieldDuplicateRule(),
            ["email"],
            [["a@x.com"], ["a@x.com"]],
            match_columns=("email",),
            id_column="missing",
        )
        == []
    )


# --- structure and column statistics -----------------------------------------------------


def test_row_width_is_opt_in_and_compares_to_the_header() -> None:
    assert _row(RowWidthRule(), {"a": 1, "b": 2}) == []
    assert _row(RowWidthRule(), {"a": 1, "b": 2}, expected=3) != []
    assert _row(RowWidthRule(), {"a": 1, "b": 2}, expected=2) == []


def test_duplicate_header_reports_the_original_name() -> None:
    issues = _engine(DuplicateHeaderRule(), ["name", "name_2", "city"], [["a", "b", "c"]])
    assert len(issues) == 1
    assert "'name'" in issues[0].message


def test_duplicate_header_is_quiet_for_distinct_names() -> None:
    assert _engine(DuplicateHeaderRule(), ["name", "city"], [["a", "b"]]) == []


def test_empty_header_reports_generated_names() -> None:
    issues = _engine(EmptyHeaderRule(), ["name", "column_2"], [["a", "b"]])
    assert len(issues) == 1
    assert issues[0].location.column == "column_2"


def test_mixed_type_column_is_reported_once() -> None:
    rows = [[str(n)] for n in range(30)] + [["not a number"]]
    issues = _engine(TypePerColumnRule(), ["amount"], rows)
    assert len(issues) == 1
    assert "1 value(s) are text" in issues[0].message


def test_uniform_and_evenly_mixed_columns_are_left_alone() -> None:
    """All-numeric is fine; half-and-half is a free-text column, not a damaged one."""
    assert _engine(TypePerColumnRule(), ["a"], [["1"], ["2"], ["3"]]) == []
    assert _engine(TypePerColumnRule(), ["a"], [["1"], ["x"], ["2"], ["y"]]) == []


def test_suspicious_default_flags_an_over_represented_placeholder() -> None:
    rows = [["0"] for _ in range(8)] + [["5"], ["7"]]
    issues = _engine(SuspiciousDefaultRule(), ["amount"], rows)
    assert len(issues) == 1
    assert "80%" in issues[0].message


def test_suspicious_default_is_quiet_below_the_threshold() -> None:
    rows = [["0"], ["5"], ["7"], ["9"]]
    assert _engine(SuspiciousDefaultRule(), ["amount"], rows) == []


def test_numeric_outlier_needs_enough_values_to_judge() -> None:
    few = [["1"], ["2"], ["1000"]]
    assert _engine(NumericOutlierRule(), ["amount"], few, columns=("amount",)) == []


def test_numeric_outlier_finds_a_value_far_outside_the_body() -> None:
    rows = [[str(n)] for n in range(1, 31)] + [["100000"]]
    issues = _engine(NumericOutlierRule(), ["amount"], rows, columns=("amount",))
    assert len(issues) == 1
    assert issues[0].location.row == 30
    assert "100000" in issues[0].message


def test_numeric_outlier_is_quiet_when_a_column_has_no_spread() -> None:
    rows = [["10"] for _ in range(30)]
    assert _engine(NumericOutlierRule(), ["amount"], rows, columns=("amount",)) == []


# --- business rules ----------------------------------------------------------------------


def test_cross_field_logic_compares_dates() -> None:
    params = {"left": "start", "operator": "<=", "right": "end"}
    assert _row(CrossFieldLogicRule(), {"start": "2020-05-01", "end": "2020-01-01"}, **params) != []
    assert _row(CrossFieldLogicRule(), {"start": "2020-01-01", "end": "2020-05-01"}, **params) == []


def test_cross_field_logic_compares_numbers() -> None:
    params = {"left": "discount", "operator": "<=", "right": "total"}
    assert _row(CrossFieldLogicRule(), {"discount": "50", "total": "10"}, **params) != []
    assert _row(CrossFieldLogicRule(), {"discount": "5", "total": "10"}, **params) == []


def test_cross_field_logic_supports_every_operator() -> None:
    for operator, left, right, expected in [
        ("<", "1", "2", False),
        ("<", "2", "1", True),
        (">", "2", "1", False),
        (">=", "1", "2", True),
        ("==", "1", "1", False),
        ("!=", "1", "1", True),
    ]:
        issues = _row(
            CrossFieldLogicRule(),
            {"a": left, "b": right},
            left="a",
            operator=operator,
            right="b",
        )
        assert bool(issues) is expected


def test_cross_field_logic_is_inert_when_unconfigured_or_incomparable() -> None:
    assert _row(CrossFieldLogicRule(), {"a": "1", "b": "2"}) == []
    params = {"left": "a", "operator": "<=", "right": "b"}
    assert _row(CrossFieldLogicRule(), {"a": "hello", "b": "world"}, **params) == []
    assert _row(CrossFieldLogicRule(), {"a": "1"}, **params) == []


def test_referential_rule_checks_against_a_list() -> None:
    params = {"ref_values": ("US", "CA"), "columns": ("country",)}
    assert _cell(ReferentialRule(), "country", "MX", **params) != []
    assert _cell(ReferentialRule(), "country", "us", **params) == []  # case-insensitive default
    assert _cell(ReferentialRule(), "country", "us", case_insensitive=False, **params) != []


def test_referential_rule_is_opt_in() -> None:
    assert _cell(ReferentialRule(), "country", "MX") == []


def test_truncation_flags_values_at_the_cap_or_ending_in_an_ellipsis() -> None:
    assert _cell(TruncationRule(), "notes", "abcde", cap=5) != []
    assert _cell(TruncationRule(), "notes", "abc", cap=5) == []
    assert _cell(TruncationRule(), "notes", "abc...", cap=99) != []


def test_value_canonicalize_maps_variants() -> None:
    mapping = {"U.S.A.": "United States", "USA": "United States"}
    issues = _cell(ValueCanonicalizeRule(), "country", "USA", mapping=mapping)
    assert issues[0].suggested_fix is not None
    assert issues[0].suggested_fix.preview_value == "United States"
    assert _cell(ValueCanonicalizeRule(), "country", "United States", mapping=mapping) == []


def test_value_canonicalize_is_inert_without_a_mapping() -> None:
    assert _cell(ValueCanonicalizeRule(), "country", "USA") == []


def test_type_mismatch_checks_the_declared_type() -> None:
    assert _cell(TypeMismatchRule(), "amount", "abc", type="number", columns=("amount",)) != []
    assert _cell(TypeMismatchRule(), "amount", "1.5", type="number", columns=("amount",)) == []
    assert _cell(TypeMismatchRule(), "qty", "1.5", type="integer", columns=("qty",)) != []
    assert _cell(TypeMismatchRule(), "d", "nope", type="date", columns=("d",)) != []
    assert _cell(TypeMismatchRule(), "d", "2020-01-01", type="date", columns=("d",)) == []
    assert _cell(TypeMismatchRule(), "b", "yes", type="boolean", columns=("b",)) == []
    assert _cell(TypeMismatchRule(), "b", "maybe", type="boolean", columns=("b",)) != []


def test_severities_match_the_catalog() -> None:
    assert ColumnUniqueRule.metadata.default_severity is Severity.ERROR
    assert DuplicateRowExactRule.metadata.default_severity is Severity.WARNING
    assert CrossFieldDuplicateRule.metadata.default_severity is Severity.INFO
    assert ReferentialRule.metadata.default_severity is Severity.ERROR
    assert NumericOutlierRule.metadata.default_severity is Severity.INFO


# --- guards ------------------------------------------------------------------------------


def test_row_scoped_rules_ignore_cell_units() -> None:
    ctx = RuleContext(
        dataset=FakeDataset(["a"], [["x"]]), params={"expected": 2, "left": "a", "right": "b"}
    )
    cell = CellUnit(0, "a", "x")
    assert list(RowWidthRule().evaluate(cell, ctx)) == []
    assert list(CrossFieldLogicRule().evaluate(cell, ctx)) == []


def test_row_width_ignores_an_empty_mapping() -> None:
    assert _row(RowWidthRule(), {}, expected=2) == []


def test_cell_scoped_business_rules_ignore_row_units_and_empty_values() -> None:
    ctx = RuleContext(
        dataset=FakeDataset(["a"], [["x"]]),
        params={
            "ref_values": ("X",),
            "columns": ("a",),
            "cap": 3,
            "mapping": {"x": "X"},
            "type": "number",
        },
    )
    row = RowUnit(0, {"a": "x"})
    for rule in (ReferentialRule(), TruncationRule(), ValueCanonicalizeRule(), TypeMismatchRule()):
        assert list(rule.evaluate(row, ctx)) == []
        assert _cell(rule, "a", None, **dict(ctx.params)) == []


def test_business_rules_respect_column_scoping() -> None:
    assert _cell(ReferentialRule(), "other", "MX", ref_values=("US",), columns=("country",)) == []
    assert _cell(TruncationRule(), "other", "abc", cap=3, columns=("notes",)) == []
    assert _cell(ValueCanonicalizeRule(), "other", "x", mapping={"x": "y"}, columns=("c",)) == []
    assert _cell(TypeMismatchRule(), "other", "abc", type="number", columns=("amount",)) == []


def test_canonicalize_ignores_a_mapping_of_the_wrong_shape() -> None:
    assert _cell(ValueCanonicalizeRule(), "country", "USA", mapping="not-a-dict") == []


def test_unknown_comparison_operator_reports_nothing() -> None:
    """A bad operator is a configuration error, so it must not accuse the data."""
    assert (
        _row(CrossFieldLogicRule(), {"a": "1", "b": "2"}, left="a", operator="~", right="b") == []
    )


def test_uniqueness_rules_skip_columns_missing_from_the_chunk() -> None:
    assert _engine(ColumnUniqueRule(), ["id"], [["A"], ["A"]], columns=("missing",)) == []
    assert _engine(DuplicateKeyRule(), ["id"], [["A"], ["A"]], key_columns=("missing",)) == []


def test_cross_field_duplicate_skips_rows_with_no_match_values() -> None:
    assert (
        _engine(
            CrossFieldDuplicateRule(),
            ["id", "email"],
            [["1", ""], ["2", ""]],
            match_columns=("email",),
            id_column="id",
        )
        == []
    )


def test_column_statistics_skip_empty_columns() -> None:
    assert _engine(TypePerColumnRule(), ["a"], [[None], [None]]) == []
    assert _engine(SuspiciousDefaultRule(), ["a"], [[None], [None]]) == []
    assert _engine(NumericOutlierRule(), ["a"], [[None]], columns=("a",)) == []


def test_numeric_outlier_skips_columns_absent_from_the_chunk() -> None:
    assert _engine(NumericOutlierRule(), ["a"], [["1"]], columns=("missing",)) == []


def test_suspicious_default_token_list_is_configurable() -> None:
    rows = [["ZZ"] for _ in range(8)] + [["5"], ["7"]]
    assert _engine(SuspiciousDefaultRule(), ["code"], rows) == []
    assert _engine(SuspiciousDefaultRule(), ["code"], rows, tokens=("zz",)) != []


def test_exact_duplicate_detection_is_opt_in() -> None:
    """Measured: it holds one key per distinct row — 107MB on a 200k-row file, for 0 findings.

    It is the only rule whose cost scales with row count rather than issue count, and the
    product ships a dedicated duplicate-detection flow, so it is off until asked for.
    """
    assert DuplicateRowExactRule.metadata.default_enabled is False


def test_no_default_on_rule_holds_state_proportional_to_row_count() -> None:
    """Guards the property that made duplicate_row_exact expensive, for future rules too."""
    from importdoctor.infrastructure.registry import build_default_registry

    row_scaled = {"uniqueness.duplicate_row_exact", "uniqueness.duplicate_key"}
    on_by_default = {
        rule.rule_id
        for rule in build_default_registry().all_rules()
        if rule.metadata.default_enabled
    }

    assert row_scaled.isdisjoint(on_by_default)
