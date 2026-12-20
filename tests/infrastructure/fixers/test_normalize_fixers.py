"""Tests for the registered normalization fixers."""

from __future__ import annotations

import pytest

from importdoctor.domain.models.issue import Issue, Location, LocationScope, Severity
from importdoctor.infrastructure.registry import build_default_registry
from tests.fakes.fake_dataset import FakeDataset


def _issue(col: str) -> Issue:
    return Issue("x", Severity.WARNING, "m", Location(LocationScope.CELL, 0, col))


@pytest.mark.parametrize(
    "rule_id,value,expected",
    [
        ("normalize.email", "  John@Example.COM ", "john@example.com"),
        ("normalize.phone", "(415) 555-0100", "4155550100"),
        ("normalize.date", "Jan 2, 2024", "2024-01-02"),
        ("normalize.number", "1,234.56", "1234.56"),
        ("normalize.currency", "$1,234.56", "1234.56"),
        ("normalize.case", "JOHN SMITH", "John Smith"),
        ("normalize.whitespace_internal", "a   b", "a b"),
    ],
)
def test_fixer_proposes_normalized_value(rule_id: str, value: str, expected: str) -> None:
    fixer = build_default_registry().fixer_for(rule_id)
    assert fixer is not None
    ds = FakeDataset(["c"], [[value]])
    fix = fixer.propose(_issue("c"), ds)
    assert fix is not None
    assert fix.new_value == expected
    assert fix.old_value == value


def test_fixer_abstains_on_clean_value() -> None:
    fixer = build_default_registry().fixer_for("normalize.email")
    assert fixer is not None
    ds = FakeDataset(["c"], [["already@clean.com"]])
    assert fixer.propose(_issue("c"), ds) is None
    assert fixer.can_fix(_issue("c"), ds) is False


def test_fixer_abstains_on_ambiguous_date() -> None:
    fixer = build_default_registry().fixer_for("normalize.date")
    assert fixer is not None
    ds = FakeDataset(["c"], [["01/02/2024"]])  # month/day ambiguous
    assert fixer.propose(_issue("c"), ds) is None


def test_fixer_can_fix_true_and_non_cell_issue() -> None:
    fixer = build_default_registry().fixer_for("normalize.email")
    assert fixer is not None
    ds = FakeDataset(["c"], [["A@B.COM"]])
    assert fixer.can_fix(_issue("c"), ds) is True  # dirty -> fixable
    dataset_issue = Issue("x", Severity.WARNING, "m", Location(LocationScope.DATASET))
    assert fixer.propose(dataset_issue, ds) is None  # no cell ref -> abstain
    numeric = FakeDataset(["c"], [[123]])
    assert fixer.propose(_issue("c"), numeric) is None  # non-str cell -> abstain
