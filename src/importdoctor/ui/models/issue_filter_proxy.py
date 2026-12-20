"""``IssueFilterProxy``: severity + text filtering/sorting over :class:`IssueListModel`.

A ``QSortFilterProxyModel`` so the view stays virtualized. Filters by an allowed-severity set and
a case-insensitive substring matched against rule id and message.

Sorting the severity column compares *urgency*, not the words. The default string comparison put
"Warning" and "Info" above "Error", so the findings that actually block an import sat at the
bottom of the list -- the exact opposite of what a data-quality tool must show first.
"""

from __future__ import annotations

from PySide6.QtCore import (
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    QSortFilterProxyModel,
    Qt,
)

from importdoctor.domain.models.issue import Severity
from importdoctor.ui.models.issue_list_model import RuleIdRole, SeverityRole

_Index = QModelIndex | QPersistentModelIndex

# Ascending order == most urgent first, so the default sort indicator surfaces errors.
_URGENCY = {Severity.ERROR.value: 0, Severity.WARNING.value: 1, Severity.INFO.value: 2}

_SEVERITY_COLUMN = 0


class IssueFilterProxy(QSortFilterProxyModel):
    """Filters issues by severity and a search string."""

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._allowed = {s.value for s in Severity}
        self._search = ""

    def set_severities(self, severities: set[Severity]) -> None:
        """Restrict to these severities (empty set shows none)."""
        self._begin_filter_change()
        self._allowed = {s.value for s in severities}
        self._end_filter_change()

    def set_search(self, text: str) -> None:
        """Case-insensitive substring filter over rule id + message."""
        self._begin_filter_change()
        self._search = text.strip().lower()
        self._end_filter_change()

    # Qt 6.10 deprecated invalidateFilter() for a begin/end pair that brackets the state change.
    # PySide6 is not pinned, so older Qt, which has only invalidateFilter(), keeps working.
    def _begin_filter_change(self) -> None:
        if hasattr(self, "beginFilterChange"):
            self.beginFilterChange()

    def _end_filter_change(self) -> None:
        if hasattr(self, "endFilterChange"):
            self.endFilterChange(QSortFilterProxyModel.Direction.Rows)
        else:
            self.invalidateFilter()

    def filterAcceptsRow(self, source_row: int, source_parent: _Index) -> bool:
        model = self.sourceModel()
        # Issues are top-level rows, so the parent is the invalid root (default index parent).
        index = model.index(source_row, 0)
        severity = model.data(index, SeverityRole)
        if severity not in self._allowed:
            return False
        if not self._search:
            return True
        rule_id = str(model.data(index, RuleIdRole) or "").lower()
        message = str(
            model.data(model.index(source_row, 3), Qt.ItemDataRole.DisplayRole) or ""
        ).lower()
        return self._search in rule_id or self._search in message

    def lessThan(self, left: _Index, right: _Index) -> bool:
        """Order the severity column by urgency; every other column compares as displayed."""
        if left.column() != _SEVERITY_COLUMN:
            return bool(super().lessThan(left, right))
        model = self.sourceModel()
        rank_left = _URGENCY.get(str(model.data(left, SeverityRole)), len(_URGENCY))
        rank_right = _URGENCY.get(str(model.data(right, SeverityRole)), len(_URGENCY))
        if rank_left != rank_right:
            return rank_left < rank_right
        # Equal urgency keeps the source order, which is already the deliberate grouping order
        # (biggest groups first, then rule and column) rather than an arbitrary reshuffle.
        return left.row() < right.row()
