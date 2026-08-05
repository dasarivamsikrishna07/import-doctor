"""``DuplicateReviewView``: review duplicate groups and request merges (Module 25).

Renders a :class:`DuplicateReport` as a tree (group → members, survivor marked) with summary
stats, and emits merge/ignore intent. The service computes groups and applies merges; the view
only displays and signals.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from importdoctor.application.services.duplicate_service import DuplicateReport

_GROUP_ID_ROLE = Qt.ItemDataRole.UserRole


class DuplicateReviewView(QWidget):
    """Displays duplicate groups and offers merge/ignore actions."""

    mergeRequested = Signal(str)  # group_id
    mergeAllRequested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("DuplicateReview")
        layout = QVBoxLayout(self)

        self._summary = QLabel("No duplicates detected", self)
        self._summary.setAccessibleName("Duplicate summary")
        layout.addWidget(self._summary)

        self._tree = QTreeWidget(self)
        self._tree.setAccessibleName("Duplicate groups")
        self._tree.setAccessibleDescription("Rows grouped by the values they share")
        self._tree.setHeaderLabels(["Row / Group", "Similarity", "Role"])
        self._tree.itemSelectionChanged.connect(self._noop_selection)
        layout.addWidget(self._tree, 1)

        actions = QHBoxLayout()
        self._merge = QPushButton("Merge selected group", self)
        self._merge.setAccessibleName("Merge the selected duplicate group")
        self._merge.setToolTip("Keep one row from this group and remove the rest")
        self._merge.setStatusTip("Keep one row from the selected group and remove the others")
        self._merge_all = QPushButton("Merge all", self)
        self._merge_all.setAccessibleName("Merge every duplicate group")
        self._merge_all.setToolTip("Keep one row from every group and remove the rest")
        self._merge_all.setStatusTip("Keep one row from every group; you can undo this")
        self._merge.clicked.connect(self._emit_merge_selected)
        self._merge_all.clicked.connect(self.mergeAllRequested)
        actions.addStretch(1)
        actions.addWidget(self._merge)
        actions.addWidget(self._merge_all)
        layout.addLayout(actions)

        self.set_report(None)

    def set_report(self, report: DuplicateReport | None) -> None:
        """Render a duplicate report (or the empty state)."""
        self._tree.clear()
        if report is None or not report.groups:
            self._summary.setText("No duplicates detected")
            self._merge.setEnabled(False)
            self._merge_all.setEnabled(False)
            return
        stats = report.stats
        self._summary.setText(
            f"{stats.group_count:,} group(s), {stats.duplicate_rows:,} duplicate row(s) "
            f"of {stats.total_rows:,}"
        )
        for group in report.groups:
            parent = QTreeWidgetItem(
                self._tree, [f"Group ({', '.join(group.key_columns)})", "", ""]
            )
            parent.setData(0, _GROUP_ID_ROLE, group.group_id)
            for member in group.members:
                role = "survivor" if member.row_index == group.representative else "duplicate"
                QTreeWidgetItem(
                    parent, [f"row {member.row_index}", f"{member.similarity_to_rep:.2f}", role]
                )
            parent.setExpanded(True)
        self._merge.setEnabled(True)
        self._merge_all.setEnabled(True)

    def _emit_merge_selected(self) -> None:
        items = self._tree.selectedItems()
        if not items:
            return
        item = items[0]
        top = item if item.parent() is None else item.parent()
        group_id = top.data(0, _GROUP_ID_ROLE)
        if isinstance(group_id, str):
            self.mergeRequested.emit(group_id)

    def _noop_selection(self) -> None:  # pragma: no cover - hook kept for future preview wiring
        pass
