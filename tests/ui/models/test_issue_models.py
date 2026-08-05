"""Tests for the issue table model and filter proxy."""

from __future__ import annotations

from importdoctor.domain.models.issue import (
    Issue,
    Location,
    LocationScope,
    Severity,
)
from importdoctor.ui.models.issue_filter_proxy import IssueFilterProxy
from importdoctor.ui.models.issue_list_model import IssueListModel


def _issue(rule_id: str, severity: Severity, message: str, row: int = 0) -> Issue:
    return Issue(
        rule_id=rule_id,
        severity=severity,
        message=message,
        location=Location(LocationScope.CELL, row, "name"),
    )


def _issues() -> list[Issue]:
    return [
        _issue("whitespace.trim", Severity.WARNING, "trailing space", 0),
        _issue("completeness.required_missing", Severity.ERROR, "value is required", 1),
        _issue("encoding.non_printable", Severity.INFO, "hidden character", 2),
    ]


def test_model_rows_and_columns(qtbot) -> None:
    model = IssueListModel()
    model.set_issues(_issues())
    assert model.rowCount() == 3
    assert model.columnCount() == 4


def test_model_display_data() -> None:
    model = IssueListModel()
    model.set_issues(_issues())
    from PySide6.QtCore import Qt

    index = model.index(1, 2)  # rule column of the error issue
    assert model.data(index, Qt.ItemDataRole.DisplayRole) == "completeness.required_missing"


def test_model_append_batch_inserts() -> None:
    model = IssueListModel()
    model.set_issues(_issues()[:1])
    model.append_batch(_issues()[1:])
    assert model.rowCount() == 3
    assert model.issue_at(2).rule_id == "encoding.non_printable"


def test_model_clear() -> None:
    model = IssueListModel()
    model.set_issues(_issues())
    model.clear()
    assert model.rowCount() == 0


def test_proxy_filters_by_severity() -> None:
    model = IssueListModel()
    model.set_issues(_issues())
    proxy = IssueFilterProxy()
    proxy.setSourceModel(model)
    proxy.set_severities({Severity.ERROR})
    assert proxy.rowCount() == 1


def test_proxy_filters_by_search() -> None:
    model = IssueListModel()
    model.set_issues(_issues())
    proxy = IssueFilterProxy()
    proxy.setSourceModel(model)
    proxy.set_search("required")
    assert proxy.rowCount() == 1
    proxy.set_search("")
    assert proxy.rowCount() == 3


def test_proxy_search_matches_rule_id() -> None:
    model = IssueListModel()
    model.set_issues(_issues())
    proxy = IssueFilterProxy()
    proxy.setSourceModel(model)
    proxy.set_search("whitespace")
    assert proxy.rowCount() == 1


def _cosmetic(count: int, rule_id: str = "whitespace.collapse_internal") -> list[Issue]:
    return [
        Issue(
            rule_id=rule_id,
            severity=Severity.INFO,
            message="repeated spaces",
            location=Location(LocationScope.CELL, row, "descr"),
        )
        for row in range(count)
    ]


def test_grouped_model_collapses_a_large_cosmetic_group() -> None:
    """The whole point: 500 findings must not become 500 rows the user has to scroll."""
    from importdoctor.application.quality.issue_groups import summarize

    model = IssueListModel()
    model.set_grouped(summarize(_cosmetic(500)).groups)

    assert model.rowCount() == 1
    assert model.is_summary_row(0) is True
    assert "500 rows" in str(model.data(model.index(0, 3)))


def test_expanding_a_summary_reveals_its_issues_without_revalidating() -> None:
    from importdoctor.application.quality.issue_groups import summarize

    model = IssueListModel()
    model.set_grouped(summarize(_cosmetic(20)).groups)

    assert model.toggle_group(0) is True
    assert model.rowCount() == 21  # the summary plus its twenty issues
    assert model.issue_at(1) is not None

    assert model.toggle_group(0) is False
    assert model.rowCount() == 1


def test_a_summary_row_has_no_single_issue() -> None:
    """Selecting a summary must not pretend to be one issue and navigate somewhere wrong."""
    from importdoctor.application.quality.issue_groups import summarize

    model = IssueListModel()
    model.set_grouped(summarize(_cosmetic(50)).groups)

    assert model.issue_at(0) is None


def test_errors_are_listed_individually_even_in_grouped_mode() -> None:
    from importdoctor.application.quality.issue_groups import summarize

    errors = [
        Issue(
            rule_id="validity.date_invalid",
            severity=Severity.ERROR,
            message="impossible date",
            location=Location(LocationScope.CELL, row, "d"),
        )
        for row in range(30)
    ]
    model = IssueListModel()
    model.set_grouped(summarize(errors).groups)

    assert model.rowCount() == 30
    assert model.is_summary_row(0) is False


def test_toggling_a_non_summary_row_does_nothing() -> None:
    model = IssueListModel()
    model.set_issues(_cosmetic(3))

    assert model.toggle_group(0) is False
    assert model.toggle_group(99) is False
    assert model.rowCount() == 3


def test_grouped_model_still_reports_severity_and_rule_for_filtering() -> None:
    """The severity filter and search work off roles, so summaries must supply them too."""
    from importdoctor.application.quality.issue_groups import summarize
    from importdoctor.ui.models.issue_list_model import RuleIdRole, SeverityRole

    model = IssueListModel()
    model.set_grouped(summarize(_cosmetic(50)).groups)

    assert model.data(model.index(0, 0), SeverityRole) == Severity.INFO.value
    assert model.data(model.index(0, 0), RuleIdRole) == "whitespace.collapse_internal"
