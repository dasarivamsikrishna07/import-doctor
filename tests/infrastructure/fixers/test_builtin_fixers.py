"""Tests for the built-in fixers (Fix proposals)."""

from __future__ import annotations

from importdoctor.domain.models.issue import Issue, Location, LocationScope, Severity
from importdoctor.domain.rules.base import Fixer
from importdoctor.infrastructure.fixers.non_printable import NonPrintableFixer
from importdoctor.infrastructure.fixers.whitespace import TrimWhitespaceFixer
from tests.fakes.fake_dataset import FakeDataset


def _issue(row: int, col: str, rule_id: str) -> Issue:
    return Issue(
        rule_id=rule_id,
        severity=Severity.WARNING,
        message="m",
        location=Location(LocationScope.CELL, row, col),
    )


def test_trim_fixer_proposes_trimmed_value() -> None:
    ds = FakeDataset(["name"], [[" bob "]])
    fixer = TrimWhitespaceFixer()
    issue = _issue(0, "name", "whitespace.trim")
    assert fixer.can_fix(issue, ds)
    fix = fixer.propose(issue, ds)
    assert fix is not None
    assert fix.rule_id == "whitespace.trim"
    assert fix.old_value == " bob "
    assert fix.new_value == "bob"
    assert fix.confidence == 1.0


def test_trim_fixer_none_when_clean() -> None:
    ds = FakeDataset(["name"], [["bob"]])
    fixer = TrimWhitespaceFixer()
    issue = _issue(0, "name", "whitespace.trim")
    assert not fixer.can_fix(issue, ds)
    assert fixer.propose(issue, ds) is None


def test_trim_fixer_propose_bulk() -> None:
    ds = FakeDataset(["name"], [[" a "], ["b "]])
    fixer = TrimWhitespaceFixer()
    issues = [_issue(0, "name", "whitespace.trim"), _issue(1, "name", "whitespace.trim")]
    fixes = list(fixer.propose_bulk(issues, ds))
    assert [f.new_value for f in fixes] == ["a", "b"]


def test_non_printable_fixer_strips_control_chars() -> None:
    ds = FakeDataset(["n"], [["a\x00b"]])
    fixer = NonPrintableFixer()
    issue = _issue(0, "n", "validity.non-printable")
    assert fixer.can_fix(issue, ds)
    fix = fixer.propose(issue, ds)
    assert fix is not None
    assert fix.new_value == "ab"


def _dataset_issue(rule_id: str) -> Issue:
    return Issue(
        rule_id=rule_id,
        severity=Severity.WARNING,
        message="m",
        location=Location(LocationScope.DATASET),
    )


def test_trim_fixer_rejects_non_cell_location() -> None:
    ds = FakeDataset(["name"], [[" bob "]])
    fixer = TrimWhitespaceFixer()
    issue = _dataset_issue("whitespace.trim")
    assert not fixer.can_fix(issue, ds)
    assert fixer.propose(issue, ds) is None


def test_trim_fixer_ignores_non_string_cell() -> None:
    ds = FakeDataset(["n"], [[5]])
    fixer = TrimWhitespaceFixer()
    issue = _issue(0, "n", "whitespace.trim")
    assert not fixer.can_fix(issue, ds)
    assert fixer.propose(issue, ds) is None


def test_non_printable_fixer_none_when_clean() -> None:
    ds = FakeDataset(["n"], [["abc"]])
    fixer = NonPrintableFixer()
    issue = _issue(0, "n", "validity.non-printable")
    assert not fixer.can_fix(issue, ds)
    assert fixer.propose(issue, ds) is None


def test_non_printable_fixer_rejects_non_cell_location() -> None:
    ds = FakeDataset(["n"], [["a\x00b"]])
    fixer = NonPrintableFixer()
    issue = _dataset_issue("validity.non-printable")
    assert not fixer.can_fix(issue, ds)
    assert fixer.propose(issue, ds) is None


def test_fixers_satisfy_protocol() -> None:
    assert isinstance(TrimWhitespaceFixer(), Fixer)
    assert isinstance(NonPrintableFixer(), Fixer)
