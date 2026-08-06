"""``IssueExplorerView``: virtualized issue table with severity/text filters (Module 24).

A thin shell over :class:`IssueListModel` + :class:`IssueFilterProxy`. Renders issues, offers
search + severity toggles + a bulk-action bar, and emits intent (issue selected, fix-all). Handles
thousands of issues via Qt view virtualization. No business logic.
"""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import QModelIndex, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QHBoxLayout,
    QHeaderView,
    QLineEdit,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from importdoctor.application.quality.issue_groups import summarize
from importdoctor.domain.models.issue import Issue, Severity
from importdoctor.ui.models.issue_filter_proxy import IssueFilterProxy
from importdoctor.ui.models.issue_list_model import IssueListModel
from importdoctor.ui.views.bulk_action_bar import BulkActionBar


class IssueExplorerView(QWidget):
    """Filterable, virtualized table of validation issues."""

    issueSelected = Signal(object)  # Issue | None
    fixAllRequested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("IssueExplorer")
        self._model = IssueListModel(self)
        self._proxy = IssueFilterProxy(self)
        self._proxy.setSourceModel(self._model)

        layout = QVBoxLayout(self)

        controls = QHBoxLayout()
        self._search = QLineEdit(self)
        self._search.setPlaceholderText("Search rule or message…")
        self._search.textChanged.connect(self._proxy.set_search)
        controls.addWidget(self._search, 1)

        self._severity_boxes: dict[Severity, QCheckBox] = {}
        for severity in Severity:
            box = QCheckBox(severity.value.title(), self)
            box.setChecked(True)
            box.toggled.connect(self._apply_severities)
            controls.addWidget(box)
            self._severity_boxes[severity] = box
        layout.addLayout(controls)

        self._table = QTableView(self)
        # The message column carries the sentence a user actually reads, so it takes the
        # remaining width rather than truncating at a default size.
        header = self._table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setStretchLastSection(True)
        self._table.setAlternatingRowColors(True)
        self._table.setWordWrap(False)
        self._table.setModel(self._proxy)
        self._table.setAccessibleName("Validation issues")
        self._search.setAccessibleName("Search issues")
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._table.setSortingEnabled(True)
        # Enabling sorting alone left the indicator on column 0 *descending*, which nobody chose
        # and which listed warnings and info above errors. Start on severity, most urgent first.
        self._table.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        self._table.selectionModel().selectionChanged.connect(self._emit_selection)
        self._table.activated.connect(self._toggle_row)
        layout.addWidget(self._table, 1)

        self._bulk = BulkActionBar(self)
        self._bulk.fixAllRequested.connect(self.fixAllRequested)
        layout.addWidget(self._bulk)

    def set_issues(self, issues: Sequence[Issue]) -> None:
        """Replace all issues and refresh the count."""
        self._model.set_issues(issues)
        self._refresh_count()

    def set_grouped_issues(self, issues: Sequence[Issue]) -> None:
        """Show the grouped view: large cosmetic groups become one expandable summary row.

        Used once a run finishes. Streaming keeps the flat list so the user sees findings
        arrive live; grouping only makes sense once the totals are known.
        """
        self._model.set_grouped(summarize(issues).groups)
        self._refresh_count()

    def append_batch(self, issues: Sequence[Issue]) -> None:
        """Append a streamed batch of issues."""
        self._model.append_batch(issues)
        self._refresh_count()

    def visible_count(self) -> int:
        """Number of issues passing the current filters."""
        return self._proxy.rowCount()

    def selected_issue(self) -> Issue | None:
        """The currently selected issue, or ``None``."""
        rows = self._table.selectionModel().selectedRows()
        if not rows:
            return None
        source = self._proxy.mapToSource(rows[0])
        return self._model.issue_at(source.row())

    def _apply_severities(self) -> None:
        allowed = {sev for sev, box in self._severity_boxes.items() if box.isChecked()}
        self._proxy.set_severities(allowed)
        self._refresh_count()

    def _toggle_row(self, index: QModelIndex) -> None:
        """Expand or collapse a summary row when the user activates it."""
        source = self._proxy.mapToSource(index)
        if self._model.is_summary_row(source.row()):
            self._model.toggle_group(source.row())
            self._refresh_count()

    def _emit_selection(self) -> None:
        self.issueSelected.emit(self.selected_issue())

    def _refresh_count(self) -> None:
        if self._model.is_grouped():
            self._bulk.set_grouped_count(self._model.issue_count(), self._proxy.rowCount())
        else:
            self._bulk.set_count(self._proxy.rowCount())
