"""Unit tests for the pure domain value objects and their invariants."""

from __future__ import annotations

import pytest

from importdoctor.domain.models import (
    Band,
    CellEdit,
    CellRef,
    Changeset,
    ColumnSchema,
    Constraints,
    Dimension,
    DimensionScore,
    DimensionWeights,
    DuplicateGroup,
    DuplicateMember,
    FixType,
    HealthScore,
    Issue,
    Location,
    LocationScope,
    MatchKind,
    Outcome,
    RuleResult,
    RuleScore,
    Schema,
    Severity,
)
from importdoctor.domain.models.session import ParseOptions, Session, SourceRef

# --- Severity ---------------------------------------------------------------------------


def test_severity_rank_ordering() -> None:
    assert Severity.ERROR.rank > Severity.WARNING.rank > Severity.INFO.rank


# --- CellRef / Location -----------------------------------------------------------------


def test_cellref_rejects_negative_row() -> None:
    with pytest.raises(ValueError, match="row must be >= 0"):
        CellRef(row=-1, column="email")


def test_cellref_rejects_empty_column() -> None:
    with pytest.raises(ValueError, match="non-empty"):
        CellRef(row=0, column="")


def test_cellref_is_orderable_and_hashable() -> None:
    a, b = CellRef(0, "a"), CellRef(0, "b")
    assert a < b
    assert {a, b, CellRef(0, "a")} == {a, b}


@pytest.mark.parametrize(
    ("scope", "row", "column"),
    [
        (LocationScope.CELL, 1, "email"),
        (LocationScope.COLUMN, None, "email"),
        (LocationScope.ROW, 1, None),
        (LocationScope.DATASET, None, None),
    ],
)
def test_location_accepts_matching_fields(
    scope: LocationScope, row: int | None, column: str | None
) -> None:
    loc = Location(scope=scope, row=row, column=column)
    assert loc.scope is scope


def test_location_rejects_mismatched_fields() -> None:
    with pytest.raises(ValueError, match="do not match scope"):
        Location(scope=LocationScope.CELL, row=1)  # missing column


def test_location_as_cell_ref() -> None:
    assert Location(LocationScope.CELL, 2, "name").as_cell_ref() == CellRef(2, "name")
    assert Location(LocationScope.DATASET).as_cell_ref() is None


# --- Issue ------------------------------------------------------------------------------


def test_issue_requires_message_and_rule_id() -> None:
    loc = Location(LocationScope.DATASET)
    with pytest.raises(ValueError, match="message"):
        Issue(rule_id="r", severity=Severity.ERROR, message="", location=loc)
    with pytest.raises(ValueError, match="rule_id"):
        Issue(rule_id="", severity=Severity.ERROR, message="bad", location=loc)


# --- Changeset --------------------------------------------------------------------------


def _edit(row: int, col: str, fix_type: FixType = FixType.EDIT) -> CellEdit:
    return CellEdit(ref=CellRef(row, col), old_value="x", new_value="y", fix_type=fix_type)


def test_changeset_counts_rows_and_types() -> None:
    cs = Changeset(
        edits=(
            _edit(0, "a", FixType.TRIM),
            _edit(0, "b", FixType.TRIM),
            _edit(1, "a", FixType.FILL),
        )
    )
    assert cs.affected_rows() == 2
    assert cs.by_type() == {FixType.TRIM: 2, FixType.FILL: 1}


def test_changeset_rejects_duplicate_cell() -> None:
    with pytest.raises(ValueError, match="at most one edit per cell"):
        Changeset(edits=(_edit(0, "a"), _edit(0, "a")))


def test_changeset_rejects_unordered_edits() -> None:
    with pytest.raises(ValueError, match="ordered by"):
        Changeset(edits=(_edit(1, "a"), _edit(0, "a")))


# --- Schema -----------------------------------------------------------------------------


def _schema(*columns: ColumnSchema, primary_key: tuple[str, ...] = ()) -> Schema:
    return Schema(schema_id="s", name="s", version=1, columns=columns, primary_key=primary_key)


def test_schema_column_lookup_and_unique_names() -> None:
    schema = _schema(ColumnSchema(name="a"), ColumnSchema(name="b"))
    assert schema.column("a") is not None
    assert schema.column("missing") is None
    with pytest.raises(ValueError, match="unique"):
        _schema(ColumnSchema(name="a"), ColumnSchema(name="a"))


def test_schema_primary_key_must_exist() -> None:
    with pytest.raises(ValueError, match="primary_key"):
        _schema(ColumnSchema(name="a"), primary_key=("missing",))


def test_schema_json_round_trip() -> None:
    schema = _schema(
        ColumnSchema(
            name="email",
            constraints=Constraints(regex=r".+@.+", unique=True),
            aliases=("e-mail",),
        ),
        primary_key=(),
    )
    restored = Schema.from_dict(schema.to_dict())
    assert restored == schema


def test_schema_json_round_trip_all_constraint_fields() -> None:
    schema = _schema(
        ColumnSchema(
            name="qty",
            constraints=Constraints(
                min=0,
                max=100,
                min_len=1,
                max_len=3,
                enum=("1", "2"),
                format="%d",
                nullable=False,
            ),
            description="quantity",
            default="0",
        ),
    )
    assert Schema.from_dict(schema.to_dict()) == schema


def test_schema_rejects_newer_format_version() -> None:
    data = _schema(ColumnSchema(name="a")).to_dict()
    data["format_version"] = 999
    with pytest.raises(ValueError, match="newer than supported"):
        Schema.from_dict(data)


# --- RuleResult -------------------------------------------------------------------------


def _rule_result(**kw: object) -> RuleResult:
    defaults: dict[str, object] = {
        "rule_id": "r",
        "dimension": Dimension.VALIDITY,
        "passed": 0,
        "warnings": 0,
        "failures": 0,
        "affected_rows": 0,
        "evaluated_rows": 10,
    }
    defaults.update(kw)
    return RuleResult(**defaults)  # type: ignore[arg-type]


def test_rule_result_outcome_score() -> None:
    passed = _rule_result(passed=10)
    warn = _rule_result(passed=8, warnings=2, affected_rows=2)
    fail = _rule_result(passed=5, warnings=2, failures=3, affected_rows=5)
    assert (passed.outcome_score, warn.outcome_score, fail.outcome_score) == (1.0, 0.5, 0.0)
    assert (passed.outcome, warn.outcome, fail.outcome) == (
        Outcome.PASSED,
        Outcome.WARNING,
        Outcome.FAILED,
    )


def test_rule_result_affected_ratio() -> None:
    assert _rule_result(affected_rows=2, evaluated_rows=10).affected_ratio == 0.2
    assert _rule_result(evaluated_rows=0).affected_ratio == 0.0


def test_rule_result_rejects_affected_over_total() -> None:
    with pytest.raises(ValueError, match="cannot exceed"):
        _rule_result(affected_rows=11, evaluated_rows=10)


# --- HealthScore ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("overall", "band"),
    [(96.0, Band.GOOD), (75.0, Band.FAIR), (50.0, Band.POOR), (10.0, Band.CRITICAL)],
)
def test_band_for_score(overall: float, band: Band) -> None:
    assert Band.for_score(overall) is band


def _health(**kw: object) -> HealthScore:
    defaults: dict[str, object] = {
        "overall": 96.0,
        "band": Band.GOOD,
        "dimensions": (),
        "total_rows": 0,
        "total_issues": 0,
        "computed_at": 0.0,
        "config_hash": "abc",
    }
    defaults.update(kw)
    return HealthScore(**defaults)  # type: ignore[arg-type]


def test_health_score_grade_and_na() -> None:
    assert _health(overall=75.0, band=Band.FAIR).grade() == "Fair"
    assert _health(overall=None, band=None).grade() == "N/A"


def test_health_score_rejects_out_of_range() -> None:
    with pytest.raises(ValueError, match=r"\[0, 100\]"):
        _health(overall=101.0, band=Band.GOOD)


def test_health_score_na_requires_both_none() -> None:
    with pytest.raises(ValueError, match="both be set or both be None"):
        _health(overall=None, band=Band.GOOD)


def _rule_score(**kw: object) -> RuleScore:
    defaults: dict[str, object] = {
        "rule_id": "r",
        "dimension": Dimension.VALIDITY,
        "outcome": Outcome.FAILED,
        "affected_rows": 1,
        "evaluated_rows": 10,
        "rule_weight": 1.0,
        "score": 0.9,
        "issue_count": 1,
    }
    defaults.update(kw)
    return RuleScore(**defaults)  # type: ignore[arg-type]


def test_rule_score_validation() -> None:
    _rule_score()  # valid baseline
    with pytest.raises(ValueError, match="non-negative"):
        _rule_score(affected_rows=-1)
    with pytest.raises(ValueError, match="cannot exceed"):
        _rule_score(affected_rows=11, evaluated_rows=10)
    with pytest.raises(ValueError, match="rule_weight must be non-negative"):
        _rule_score(rule_weight=-1.0)
    with pytest.raises(ValueError, match=r"score must be in \[0, 1\]"):
        _rule_score(score=1.5)


def test_dimension_score_weight_must_be_non_negative() -> None:
    with pytest.raises(ValueError, match="weight must be non-negative"):
        DimensionScore(dimension=Dimension.VALIDITY, value=50.0, weight=-1.0, rules=())


def test_dimension_weights_validation() -> None:
    DimensionWeights()  # defaults valid
    with pytest.raises(ValueError, match="non-negative"):
        DimensionWeights(validity=-1.0)
    with pytest.raises(ValueError, match="cannot all be zero"):
        DimensionWeights(0.0, 0.0, 0.0, 0.0, 0.0, 0.0)


# --- DuplicateGroup ---------------------------------------------------------------------


def _member(row: int, sim: float = 1.0) -> DuplicateMember:
    return DuplicateMember(row_index=row, similarity_to_rep=sim)


def test_duplicate_group_invariants() -> None:
    grp = DuplicateGroup(
        group_id="g",
        kind=MatchKind.EXACT,
        key_columns=("email",),
        representative=1,
        members=(_member(1), _member(4), _member(9)),
        confidence=1.0,
        rule_id="uniqueness.duplicate_key",
    )
    assert grp.representative in grp.member_rows
    assert grp.member_rows == (1, 4, 9)
    with pytest.raises(ValueError, match="at least two"):
        DuplicateGroup("g", MatchKind.EXACT, ("email",), 1, (_member(1),), 1.0, "r")
    with pytest.raises(ValueError, match="must be sorted"):
        DuplicateGroup("g", MatchKind.EXACT, ("email",), 1, (_member(4), _member(1)), 1.0, "r")
    with pytest.raises(ValueError, match=r"confidence 1\.0"):
        DuplicateGroup("g", MatchKind.EXACT, ("email",), 1, (_member(1), _member(2)), 0.9, "r")


# --- Session ----------------------------------------------------------------------------


def test_session_journal_is_append_only_on_record() -> None:
    session = Session(
        session_id="abc",
        source_ref=SourceRef(path="data/sample.csv", size_bytes=10, mtime=1.0, format="csv"),
        parse_options=ParseOptions(),
    )
    session.record([_edit(0, "a"), _edit(1, "a")])
    session.record([_edit(2, "a")])
    assert len(session.fix_journal) == 3
