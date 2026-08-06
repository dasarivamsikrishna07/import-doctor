"""``IssueListModel``: a ``QAbstractTableModel`` over issues, flat or grouped.

Virtualized by Qt's view (only visible rows are painted), so it scales to many thousands of
issues. Supports incremental appends (``append_batch``) for streamed validation. Columns:
Severity, Location, Rule, Message. Read-only; the model never mutates the dataset.

When a run finishes, :meth:`set_grouped` swaps the flat list for a grouped one: a large,
non-error group becomes a single summary row the user can expand in place. Virtualization alone
is not enough — Qt will happily paint sixty thousand rows, but nobody can read them. Expanding
inserts the group's own issues, which it has been carrying all along, so drilling down never
re-runs validation.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from PySide6.QtCore import (
    QAbstractTableModel,
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    Qt,
)

from importdoctor.application.quality.issue_groups import IssueGroup
from importdoctor.domain.models.issue import Issue, LocationScope
from importdoctor.ui.display import row_number

_Index = QModelIndex | QPersistentModelIndex

_HEADERS = ("Severity", "Location", "Rule", "Message")

# Custom roles for proxy filtering / styling without re-parsing display text.
SeverityRole = Qt.ItemDataRole.UserRole + 1
RuleIdRole = Qt.ItemDataRole.UserRole + 2

_EXPANDED_MARKER = "▾"
_COLLAPSED_MARKER = "▸"


def _location_text(issue: Issue) -> str:
    loc = issue.location
    # A cell/row location without a row number would have rendered the word "None" at the user.
    # Naming just the column is less precise but at least true.
    if loc.scope is LocationScope.CELL:
        if loc.row is None:
            return f"column {loc.column}"
        return f"row {row_number(loc.row)}, {loc.column}"
    if loc.scope is LocationScope.ROW:
        return "dataset" if loc.row is None else f"row {row_number(loc.row)}"
    if loc.scope is LocationScope.COLUMN:
        return f"column {loc.column}"
    return "dataset"


@dataclass(slots=True)
class _Row:
    """One visible line: an individual issue, or a summary standing for a whole group."""

    issue: Issue | None = None
    group: IssueGroup | None = None
    expanded: bool = False

    @property
    def is_summary(self) -> bool:
        return self.group is not None


class IssueListModel(QAbstractTableModel):
    """Table model exposing issues as (severity, location, rule, message) rows."""

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._issues: list[Issue] = []
        self._rows: list[_Row] = []

    # --- Qt model API ------------------------------------------------------------------------

    def rowCount(self, parent: _Index | None = None) -> int:
        if parent is not None and parent.isValid():
            return 0
        return len(self._rows)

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
        row = self._rows[index.row()]
        if row.group is not None:
            return _group_data(row, index.column(), role)
        issue = row.issue
        if issue is None:
            return None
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
        """Replace all issues with a flat, ungrouped list (full reset)."""
        self.beginResetModel()
        self._issues = list(issues)
        self._rows = [_Row(issue=issue) for issue in self._issues]
        self.endResetModel()

    def set_grouped(self, groups: Sequence[IssueGroup]) -> None:
        """Replace the contents with grouped rows, collapsing the large cosmetic ones."""
        self.beginResetModel()
        self._issues = [issue for group in groups for issue in group.issues]
        rows: list[_Row] = []
        for group in groups:
            if group.is_collapsible:
                rows.append(_Row(group=group))
            else:
                rows.extend(_Row(issue=issue) for issue in group.issues)
        self._rows = rows
        self.endResetModel()

    def toggle_group(self, row: int) -> bool:
        """Expand or collapse the summary at ``row``; returns whether it is now expanded.

        The issues come from the group itself, so drilling down never re-runs validation.
        """
        if not 0 <= row < len(self._rows):
            return False
        entry = self._rows[row]
        group = entry.group
        if group is None:
            return False
        span = len(group.issues)
        if entry.expanded:
            self.beginRemoveRows(QModelIndex(), row + 1, row + span)
            del self._rows[row + 1 : row + 1 + span]
            self.endRemoveRows()
            entry.expanded = False
            return False
        self.beginInsertRows(QModelIndex(), row + 1, row + span)
        self._rows[row + 1 : row + 1] = [_Row(issue=issue) for issue in group.issues]
        self.endInsertRows()
        entry.expanded = True
        return True

    def issue_count(self) -> int:
        """How many issues the model represents, whether or not they are collapsed."""
        return len(self._issues)

    def is_grouped(self) -> bool:
        """Whether any row currently stands for a group rather than a single issue."""
        return any(row.is_summary for row in self._rows)

    def is_summary_row(self, row: int) -> bool:
        """Whether ``row`` is a group summary rather than an individual issue."""
        return 0 <= row < len(self._rows) and self._rows[row].is_summary

    def append_batch(self, issues: Sequence[Issue]) -> None:
        """Append a streamed batch of issues without resetting the model."""
        if not issues:
            return
        start = len(self._rows)
        self.beginInsertRows(QModelIndex(), start, start + len(issues) - 1)
        self._issues.extend(issues)
        self._rows.extend(_Row(issue=issue) for issue in issues)
        self.endInsertRows()

    def clear(self) -> None:
        """Remove all issues."""
        self.set_issues([])

    def issue_at(self, row: int) -> Issue | None:
        """The :class:`Issue` at ``row``, or ``None`` when that row is a group summary."""
        if not 0 <= row < len(self._rows):
            return None
        return self._rows[row].issue


def _group_data(row: _Row, column: int, role: int) -> object:
    group = row.group
    if group is None:
        return None
    if role == SeverityRole:
        return group.severity.value
    if role == RuleIdRole:
        return group.rule_id
    if role == Qt.ItemDataRole.DisplayRole:
        marker = _EXPANDED_MARKER if row.expanded else _COLLAPSED_MARKER
        where = f"column {group.column}" if group.column else "dataset"
        return (
            group.severity.value.title(),
            where,
            group.rule_id,
            f"{marker} {group.summary()}",
        )[column]
    return None
