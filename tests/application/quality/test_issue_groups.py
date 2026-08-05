"""Tests for issue grouping.

The point of grouping is that a result with ~89,000 findings is unreadable, so these check the
two things that make it useful: important findings are never collapsed away, and the ordering
does not move between runs.
"""

from __future__ import annotations

from importdoctor.application.quality.issue_groups import (
    PREVIEW_EXAMPLES,
    SMALL_GROUP,
    IssueGroup,
    group_issues,
    summarize,
)
from importdoctor.domain.models.issue import Issue, Location, LocationScope, Severity


def _issue(
    rule_id: str,
    row: int,
    column: str = "name",
    severity: Severity = Severity.INFO,
    message: str = "repeated spaces",
) -> Issue:
    return Issue(
        rule_id=rule_id,
        severity=severity,
        message=message,
        location=Location(LocationScope.CELL, row, column),
    )


def _many(rule_id: str, count: int, **kwargs: object) -> list[Issue]:
    return [_issue(rule_id, row, **kwargs) for row in range(count)]  # type: ignore[arg-type]


def test_issues_group_by_rule_and_column() -> None:
    groups = group_issues(
        [
            _issue("whitespace.trim", 0, "name"),
            _issue("whitespace.trim", 1, "name"),
            _issue("whitespace.trim", 2, "city"),
        ]
    )

    assert len(groups) == 2
    assert {(g.rule_id, g.column, g.count) for g in groups} == {
        ("whitespace.trim", "name", 2),
        ("whitespace.trim", "city", 1),
    }


def test_a_large_cosmetic_group_collapses() -> None:
    groups = group_issues(_many("whitespace.collapse_internal", 500))

    assert groups[0].is_collapsible is True
    assert groups[0].count == 500


def test_a_small_group_is_not_collapsed() -> None:
    """Turning three rows into "3 rows affected" costs a click and saves nothing."""
    groups = group_issues(_many("whitespace.trim", SMALL_GROUP))

    assert groups[0].is_collapsible is False


def test_errors_are_never_collapsed_however_many_there_are() -> None:
    """A user must look at each error to decide what to do; a count tells them nothing."""
    groups = group_issues(_many("validity.date_invalid", 5_000, severity=Severity.ERROR))

    assert groups[0].count == 5_000
    assert groups[0].is_collapsible is False


def test_a_group_keeps_every_issue_for_fixing_and_drill_down() -> None:
    """Fix-all builds one fix per cell, so collapsing must not discard the issues."""
    groups = group_issues(_many("whitespace.trim", 100))

    assert len(groups[0].issues) == 100
    assert len(groups[0].examples) == PREVIEW_EXAMPLES


def test_a_group_takes_the_severity_of_its_worst_member() -> None:
    """A group must never read softer than the most serious thing inside it."""
    groups = group_issues(
        [
            _issue("r", 0, severity=Severity.INFO),
            _issue("r", 1, severity=Severity.ERROR),
            _issue("r", 2, severity=Severity.WARNING),
        ]
    )

    assert groups[0].severity is Severity.ERROR


def test_ordering_puts_errors_first_then_the_biggest_groups() -> None:
    groups = group_issues(
        [
            *_many("info.big", 50, column="a"),
            *_many("info.small", 10, column="b"),
            *_many("err", 2, column="c", severity=Severity.ERROR),
            *_many("warn", 30, column="d", severity=Severity.WARNING),
        ]
    )

    assert [g.rule_id for g in groups] == ["err", "warn", "info.big", "info.small"]


def test_ordering_is_stable_for_equally_sized_groups() -> None:
    """Equal groups must not swap places between runs, or a report is not reproducible."""
    issues = [
        *_many("b.rule", 10, column="z"),
        *_many("a.rule", 10, column="y"),
        *_many("a.rule", 10, column="x"),
    ]

    first = [(g.rule_id, g.column) for g in group_issues(issues)]
    second = [(g.rule_id, g.column) for g in group_issues(list(reversed(issues)))]

    assert first == second
    assert first == [("a.rule", "x"), ("a.rule", "y"), ("b.rule", "z")]


def test_affected_rows_counts_distinct_rows_not_findings() -> None:
    """Two problems in one row is one affected row — that is the number people judge scale by."""
    group = IssueGroup(
        rule_id="r",
        severity=Severity.INFO,
        column="name",
        issues=(_issue("r", 0), _issue("r", 0), _issue("r", 1)),
    )

    assert group.count == 3
    assert group.affected_rows == 2


def test_summary_reads_as_a_sentence() -> None:
    group = group_issues(_many("whitespace.collapse_internal", 40, column="descr"))[0]

    assert group.summary() == "repeated spaces (40 rows in 'descr')"


def test_summary_distinguishes_values_from_rows() -> None:
    group = IssueGroup(
        rule_id="r",
        severity=Severity.INFO,
        column="name",
        issues=(_issue("r", 0), _issue("r", 0), _issue("r", 1)),
    )

    assert group.summary() == "repeated spaces (3 values across 2 rows in 'name')"


def test_summary_handles_findings_with_no_row() -> None:
    dataset_issue = Issue(
        rule_id="structure.duplicate_header",
        severity=Severity.WARNING,
        message="duplicate header",
        location=Location(LocationScope.DATASET),
    )

    group = group_issues([dataset_issue])[0]

    assert group.column is None
    assert group.summary() == "duplicate header (1 findings)"


def test_summary_of_a_single_row_is_singular() -> None:
    assert group_issues([_issue("r", 0)])[0].summary() == "repeated spaces (1 row in 'name')"


def test_grouped_view_reports_how_much_it_saved() -> None:
    """displayed_rows is the number that says whether the result is readable at all."""
    grouped = summarize(
        [
            *_many("whitespace.collapse_internal", 57_775, column="descr"),
            *_many("validity.date_invalid", 3, column="d", severity=Severity.ERROR),
        ]
    )

    assert grouped.total_issues == 57_778
    assert grouped.displayed_rows == 4  # one summary line, plus the three errors in full
    assert grouped.error_count == 3


def test_grouped_view_can_be_filtered_by_severity() -> None:
    grouped = summarize(
        [
            *_many("warn", 8, severity=Severity.WARNING),
            *_many("info", 8, severity=Severity.INFO),
        ]
    )

    assert len(grouped.by_severity(Severity.WARNING)) == 1
    assert len(grouped.by_severity(Severity.ERROR)) == 0


def test_grouping_nothing_is_empty_not_an_error() -> None:
    grouped = summarize([])

    assert grouped.groups == ()
    assert grouped.total_issues == 0
    assert grouped.displayed_rows == 0
