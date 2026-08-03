"""``IssueFilterProxy``: severity + text filtering/sorting over :class:`IssueListModel`.

A ``QSortFilterProxyModel`` so the view stays virtualized. Filters by an allowed-severity set and
a case-insensitive substring matched against rule id and message.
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


class IssueFilterProxy(QSortFilterProxyModel):
    """Filters issues by severity and a search string."""

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._allowed = {s.value for s in Severity}
        self._search = ""

    def set_severities(self, severities: set[Severity]) -> None:
        """Restrict to these severities (empty set shows none)."""
        self._allowed = {s.value for s in severities}
        self.invalidateFilter()

    def set_search(self, text: str) -> None:
        """Case-insensitive substring filter over rule id + message."""
        self._search = text.strip().lower()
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
