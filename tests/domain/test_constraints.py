"""Tests for the per-column constraint rules."""

from __future__ import annotations

import pytest

from importdoctor.domain.models.column import ColumnType
from importdoctor.domain.models.issue import Issue
from importdoctor.domain.rules.base import CellUnit, RowUnit, Rule, RuleContext
from importdoctor.domain.rules.constraints import (
    EnumRule,
    LengthRule,
    RangeRule,
    RegexConstraintRule,
    RequiredRule,
    TypeRule,
)
from importdoctor.domain.types import CellValue
from tests.fakes.fake_dataset import FakeDataset

_CTX = RuleContext(dataset=FakeDataset(["a"], [["x"]]))


def _run(rule: Rule, value: CellValue, column: str = "a") -> list[Issue]:
    return list(rule.evaluate(CellUnit(0, column, value), _CTX))


def test_required_rule() -> None:
    rule = RequiredRule("a")
    assert _run(rule, "") and _run(rule, None)
    assert not _run(rule, "value")
    assert not _run(rule, "", column="b")  # other column ignored
    assert rule.column == "a"


def test_required_rule_ignores_row_units() -> None:
    rule = RequiredRule("a")
    assert list(rule.evaluate(RowUnit(0, {"a": ""}), _CTX)) == []


def test_regex_rule() -> None:
    rule = RegexConstraintRule("a", r"^[A-Z]+$")
    assert not _run(rule, "AB")
    assert _run(rule, "ab")
    assert not _run(rule, "")  # empty skipped


def test_range_rule() -> None:
    rule = RangeRule("a", 0.0, 10.0)
    assert not _run(rule, "5")
    assert _run(rule, "-1")
    assert _run(rule, "11")
    assert not _run(rule, "not-a-number")  # type rule handles non-numeric
    assert not _run(rule, "")


def test_length_rule() -> None:
    rule = LengthRule("a", 2, 4)
    assert not _run(rule, "abc")
    assert _run(rule, "a")
    assert _run(rule, "abcde")
    assert not _run(rule, "")


def test_enum_rule() -> None:
    rule = EnumRule("a", ("HR", "FIN"))
    assert not _run(rule, "HR")
    assert _run(rule, "XX")
    assert not _run(rule, "")


@pytest.mark.parametrize(
    ("ctype", "good", "bad"),
    [
        (ColumnType.INTEGER, "42", "x"),
        (ColumnType.DECIMAL, "1.5", "x"),
        (ColumnType.FLOAT, "1.5", "x"),
        (ColumnType.BOOLEAN, "true", "maybe"),
        (ColumnType.DATE, "2026-01-01", "nope"),
        (ColumnType.DATETIME, "2026-01-01T09:00:00", "nope"),
        (ColumnType.EMAIL, "a@b.com", "a"),
        (ColumnType.URL, "http://x.com", "x"),
    ],
)
def test_type_rule(ctype: ColumnType, good: str, bad: str) -> None:
    rule = TypeRule("a", ctype)
    assert not _run(rule, good)
    assert _run(rule, bad)
    assert not _run(rule, "")  # empty skipped


@pytest.mark.parametrize("ctype", [ColumnType.STRING, ColumnType.PHONE])
def test_type_rule_permissive_types(ctype: ColumnType) -> None:
    assert not _run(TypeRule("a", ctype), "anything at all")
