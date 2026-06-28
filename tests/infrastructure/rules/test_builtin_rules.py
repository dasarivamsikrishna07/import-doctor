"""Tests for the built-in validation rules."""

from __future__ import annotations

from collections.abc import Iterator

from importdoctor.domain.models.issue import Issue, LocationScope, Severity
from importdoctor.domain.rules.base import CellUnit, Rule, RuleContext, WorkUnit
from importdoctor.infrastructure.rules.non_printable import NonPrintableRule
from importdoctor.infrastructure.rules.required_field import RequiredFieldRule
from importdoctor.infrastructure.rules.whitespace import TrimWhitespaceRule
from tests.fakes.fake_dataset import FakeDataset

_CTX = RuleContext(dataset=FakeDataset(["a"], [["x"]]))


def _run(rule: Rule, unit: WorkUnit, ctx: RuleContext = _CTX) -> list[Issue]:
    result: Iterator[Issue] = rule.evaluate(unit, ctx)
    return list(result)


def test_trim_flags_trailing_whitespace() -> None:
    issues = _run(TrimWhitespaceRule(), CellUnit(0, "name", " bob "))
    assert len(issues) == 1
    issue = issues[0]
    assert issue.rule_id == "whitespace.trim"
    assert issue.severity is Severity.WARNING
    assert issue.location.scope is LocationScope.CELL
    assert issue.suggested_fix is not None
    assert issue.suggested_fix.preview_value == "bob"


def test_trim_ignores_clean_value() -> None:
    assert _run(TrimWhitespaceRule(), CellUnit(0, "name", "bob")) == []


def test_trim_ignores_non_string() -> None:
    assert _run(TrimWhitespaceRule(), CellUnit(0, "n", 5)) == []


def test_required_field_flags_empty_required() -> None:
    ctx = RuleContext(dataset=_CTX.dataset, params={"required_columns": ("email",)})
    issues = _run(RequiredFieldRule(), CellUnit(0, "email", ""), ctx)
    assert len(issues) == 1
    assert issues[0].severity is Severity.ERROR


def test_required_field_ignores_non_required_column() -> None:
    ctx = RuleContext(dataset=_CTX.dataset, params={"required_columns": ("email",)})
    assert _run(RequiredFieldRule(), CellUnit(0, "name", ""), ctx) == []


def test_required_field_ignores_present_value() -> None:
    ctx = RuleContext(dataset=_CTX.dataset, params={"required_columns": ("email",)})
    assert _run(RequiredFieldRule(), CellUnit(0, "email", "a@b.com"), ctx) == []


def test_required_field_without_params_emits_nothing() -> None:
    assert _run(RequiredFieldRule(), CellUnit(0, "email", "")) == []


def test_required_field_ignores_non_collection_param() -> None:
    ctx = RuleContext(dataset=_CTX.dataset, params={"required_columns": "email"})
    assert _run(RequiredFieldRule(), CellUnit(0, "email", ""), ctx) == []


def test_non_printable_flags_control_char() -> None:
    issues = _run(NonPrintableRule(), CellUnit(0, "n", "a\x00b"))
    assert len(issues) == 1
    assert issues[0].suggested_fix is not None
    assert issues[0].suggested_fix.preview_value == "ab"


def test_non_printable_ignores_clean_value() -> None:
    assert _run(NonPrintableRule(), CellUnit(0, "n", "abc")) == []


def test_rules_satisfy_protocol() -> None:
    assert isinstance(TrimWhitespaceRule(), Rule)
    assert isinstance(RequiredFieldRule(), Rule)
    assert isinstance(NonPrintableRule(), Rule)
