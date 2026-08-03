"""``IssueListModel``: a ``QAbstractTableModel`` over a list of :class:`Issue`.

Virtualized by Qt's view (only visible rows are painted), so it scales to many thousands of
issues. Supports incremental appends (``append_batch``) for streamed validation. Columns:
Severity, Location, Rule, Message. Read-only; the model never mutates the dataset.
"""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import (
    QAbstractTableModel,
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    Qt,
)

from importdoctor.domain.models.issue import Issue, LocationScope

_Index = QModelIndex | QPersistentModelIndex

_HEADERS = ("Severity", "Location", "Rule", "Message")

# Custom roles for proxy filtering / styling without re-parsing display text.
SeverityRole = Qt.ItemDataRole.UserRole + 1
RuleIdRole = Qt.ItemDataRole.UserRole + 2


def _location_text(issue: Issue) -> str:
    loc = issue.location
    if loc.scope is LocationScope.CELL:
        return f"row {loc.row}, {loc.column}"
    if loc.scope is LocationScope.ROW:
        return f"row {loc.row}"
    if loc.scope is LocationScope.COLUMN:
        return f"column {loc.column}"
    return "dataset"


class IssueListModel(QAbstractTableModel):
    """Table model exposing issues as (severity, location, rule, message) rows."""

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._issues: list[Issue] = []

    # --- Qt model API ------------------------------------------------------------------------

    def rowCount(self, parent: _Index | None = None) -> int:
        if parent is not None and parent.isValid():
            return 0
        return len(self._issues)

    def columnCount(self, parent: _Index | None = None) -> int:
        if parent is not None and parent.isValid():
            return 0
        return len(_HEADERS)

    def headerData(
        self,
        section: int,
        orientation: Qt.Orientation,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> object:
        if orientation is Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return _HEADERS[section]
        return None

    def data(self, index: _Index, role: int = Qt.ItemDataRole.DisplayRole) -> object:
        if not index.isValid():
            return None
        issue = self._issues[index.row()]
        if role == SeverityRole:
            return issue.severity.value
        if role == RuleIdRole:
            return issue.rule_id
        if role == Qt.ItemDataRole.DisplayRole:
            return (
                issue.severity.value.title(),
                _location_text(issue),
                issue.rule_id,
                issue.message,
            )[index.column()]
        return None

    # --- data management ---------------------------------------------------------------------

    def set_issues(self, issues: Sequence[Issue]) -> None:
        """Replace all issues (full reset)."""
        self.beginResetModel()
        self._issues = list(issues)
        self.endResetModel()

    def append_batch(self, issues: Sequence[Issue]) -> None:
        """Append a streamed batch of issues without resetting the model."""
        if not issues:
            return
        start = len(self._issues)
        self.beginInsertRows(QModelIndex(), start, start + len(issues) - 1)
        self._issues.extend(issues)
        self.endInsertRows()

    def clear(self) -> None:
        """Remove all issues."""
        self.set_issues([])

    def issue_at(self, row: int) -> Issue:
        """The :class:`Issue` at ``row`` (source-model row)."""
        return self._issues[row]
