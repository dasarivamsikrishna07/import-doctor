"""Edge-case coverage for value-object validation branches."""

from __future__ import annotations

import pytest

from importdoctor.domain.models.duplicates import DuplicateGroup, DuplicateMember, MatchKind
from importdoctor.domain.models.health import Dimension, DimensionScore
from importdoctor.domain.models.issue import Location, LocationScope
from importdoctor.domain.models.rule_result import RuleResult


def _members(*rows: int) -> tuple[DuplicateMember, ...]:
    return tuple(DuplicateMember(row_index=r, similarity_to_rep=1.0) for r in rows)


def test_duplicate_member_rejects_negative_row() -> None:
    with pytest.raises(ValueError, match="row_index must be >= 0"):
        DuplicateMember(row_index=-1, similarity_to_rep=1.0)


def test_duplicate_member_rejects_similarity_out_of_range() -> None:
    with pytest.raises(ValueError, match=r"similarity_to_rep must be in \[0, 1\]"):
        DuplicateMember(row_index=0, similarity_to_rep=1.5)


def test_duplicate_group_representative_must_be_member() -> None:
    with pytest.raises(ValueError, match="representative must be one of"):
        DuplicateGroup("g", MatchKind.EXACT, ("c",), 9, _members(1, 2), 1.0, "r")


@pytest.mark.parametrize("confidence", [0.0, 1.5])
def test_duplicate_group_confidence_range(confidence: float) -> None:
    with pytest.raises(ValueError, match=r"confidence must be in \(0, 1\]"):
        DuplicateGroup("g", MatchKind.FUZZY, ("c",), 1, _members(1, 2), confidence, "r")


def test_dimension_score_value_range() -> None:
    with pytest.raises(ValueError, match="must be in"):
        DimensionScore(dimension=Dimension.VALIDITY, value=150.0, weight=1.0, rules=())


def test_location_row_negative_is_rejected() -> None:
    with pytest.raises(ValueError, match="row must be >= 0"):
        Location(scope=LocationScope.CELL, row=-1, column="email")


def test_location_empty_column_when_set_is_rejected() -> None:
    with pytest.raises(ValueError, match="non-empty when set"):
        Location(scope=LocationScope.COLUMN, column="")


def test_rule_result_rejects_negative_counts() -> None:
    with pytest.raises(ValueError, match="must be non-negative"):
        RuleResult(
            "r",
            dimension=Dimension.VALIDITY,
            passed=-1,
            warnings=0,
            failures=0,
            affected_rows=0,
            evaluated_rows=0,
        )


def test_rule_result_rejects_negative_weight() -> None:
    with pytest.raises(ValueError, match="rule_weight must be non-negative"):
        RuleResult(
            "r",
            dimension=Dimension.VALIDITY,
            passed=0,
            warnings=0,
            failures=0,
            affected_rows=0,
            evaluated_rows=0,
            rule_weight=-1.0,
        )
