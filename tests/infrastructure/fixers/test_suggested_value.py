"""Tests for the shared suggested-value fixer and the rule/fixer pairing invariant."""

from __future__ import annotations

from importdoctor.domain.models.issue import (
    FixSuggestion,
    Issue,
    Location,
    LocationScope,
    Severity,
)
from importdoctor.domain.types import CellValue
from importdoctor.infrastructure.fixers.suggested_value import SuggestedValueFixer
from importdoctor.infrastructure.registry import build_default_registry
from tests.fakes.fake_dataset import FakeDataset


def _issue(preview: CellValue, *, scope: LocationScope = LocationScope.CELL) -> Issue:
    location = Location(scope, 0, "name") if scope is LocationScope.CELL else Location(scope, row=0)
    return Issue(
        rule_id="whitespace.nbsp",
        severity=Severity.WARNING,
        message="x",
        location=location,
        suggested_fix=(
            None if preview is None else FixSuggestion("whitespace.nbsp", "Fix it", preview)
        ),
    )


class _Fixer(SuggestedValueFixer):
    rule_id = "whitespace.nbsp"


def test_applies_the_value_the_rule_computed() -> None:
    dataset = FakeDataset(["name"], [["John Smith"]])

    fix = _Fixer().propose(_issue("John Smith!"), dataset)

    assert fix is not None
    assert fix.old_value == "John Smith"
    assert fix.new_value == "John Smith!"
    assert fix.label == "Fix it"
    assert fix.rule_id == "whitespace.nbsp"


def test_no_fix_without_a_suggestion() -> None:
    dataset = FakeDataset(["name"], [["x"]])

    assert _Fixer().propose(_issue(None), dataset) is None
    assert _Fixer().can_fix(_issue(None), dataset) is False


def test_no_fix_when_the_value_is_already_correct() -> None:
    """Re-applying a fix would put a no-op edit in the journal and the undo history."""
    dataset = FakeDataset(["name"], [["already"]])

    assert _Fixer().propose(_issue("already"), dataset) is None


def test_no_fix_for_an_issue_that_is_not_about_a_cell() -> None:
    dataset = FakeDataset(["name"], [["x"]])

    assert _Fixer().propose(_issue("y", scope=LocationScope.ROW), dataset) is None


def test_bulk_proposals_skip_the_inapplicable_ones() -> None:
    dataset = FakeDataset(["name"], [["x"]])

    fixes = list(_Fixer().propose_bulk([_issue("y"), _issue(None)], dataset))

    assert len(fixes) == 1


def test_every_rule_claiming_a_fixer_has_one() -> None:
    """A rule advertising a repair the product cannot perform is a broken promise.

    The UI reads ``has_fixer`` to decide whether to offer "Fix", so a mismatch shows the user
    an action that quietly does nothing.
    """
    registry = build_default_registry()

    missing = [
        rule.rule_id
        for rule in registry.all_rules()
        if rule.metadata.has_fixer and registry.fixer_for(rule.rule_id) is None
    ]

    assert missing == []


def test_no_fixer_is_registered_for_a_rule_that_disclaims_one() -> None:
    """The reverse mismatch hides a working repair from the user."""
    registry = build_default_registry()

    orphans = [
        rule.rule_id
        for rule in registry.all_rules()
        if not rule.metadata.has_fixer and registry.fixer_for(rule.rule_id) is not None
    ]

    assert orphans == []
