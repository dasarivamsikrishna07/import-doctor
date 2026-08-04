"""Tests for the quality summarizer (pure derivation from existing results)."""

from __future__ import annotations

from importdoctor.application.quality.summary import summarize
from importdoctor.domain.models.health import Band, HealthScore
from importdoctor.domain.models.issue import Issue, Location, LocationScope, Severity
from importdoctor.domain.models.template import ReadinessSummary


def _cell(rule: str, sev: Severity) -> Issue:
    return Issue(rule, sev, "m", Location(LocationScope.CELL, 0, "c"))


def _health(overall: float = 82.0, rows: int = 100) -> HealthScore:
    return HealthScore(overall, Band.FAIR, (), rows, 0, 0.0, "x")


def test_categorizes_issues_by_bucket() -> None:
    issues = [
        _cell("validity.type_mismatch", Severity.ERROR),
        _cell("validity.regex_constraint", Severity.WARNING),
        _cell("normalize.email", Severity.WARNING),
        _cell("normalize.date", Severity.WARNING),
        Issue("structure.header_mismatch", Severity.ERROR, "m", Location(LocationScope.DATASET)),
        _cell("whitespace.trim", Severity.INFO),
    ]
    s = summarize(issues, _health())
    assert (s.errors, s.warnings, s.infos) == (2, 3, 1)
    assert s.invalid_formats == 2  # both validity.*
    assert s.normalization_opportunities == 2
    assert s.missing_required == 1
    assert s.total_issues == 6


def test_health_and_readiness_and_rows() -> None:
    s = summarize([], _health(90.0, 250), readiness=ReadinessSummary(2, 2, (), (), 0, 0))
    assert s.overall == 90.0
    assert s.band == "Fair"
    assert s.ready is True
    assert s.total_rows == 250


def test_ready_is_none_without_template() -> None:
    assert summarize([], _health()).ready is None


def test_na_health_when_absent() -> None:
    s = summarize([], None)
    assert s.overall is None
    assert s.band == "N/A"
    assert s.total_rows == 0


def test_duplicates_from_report_take_precedence() -> None:
    s = summarize([], _health(), duplicate_rows=7)
    assert s.duplicates == 7


def test_duplicates_fall_back_to_uniqueness_issues() -> None:
    issues = [
        Issue(
            "uniqueness.duplicate_key", Severity.WARNING, "m", Location(LocationScope.ROW, row=1)
        ),
        Issue(
            "uniqueness.column_unique", Severity.ERROR, "m", Location(LocationScope.CELL, 2, "c")
        ),
    ]
    assert summarize(issues, _health()).duplicates == 2
