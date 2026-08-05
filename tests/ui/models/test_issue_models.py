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
