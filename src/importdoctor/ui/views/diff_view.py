"""``DiffView``: before/after table over a :class:`Changeset` (Module 27).

Displays the value-level edits a fix would make (or made), with a summary line and undo/redo
intent. Backed by :class:`DiffTableModel`; see ``docs/05-ui-ux/06-diff-viewer-ui.md``.
"""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from importdoctor.domain.models.fix import Changeset
from importdoctor.ui.models.diff_table_model import DiffTableModel


class DiffView(QWidget):
    """Renders a changeset as a before/after table with undo/redo controls."""

    undoRequested = Signal()
    redoRequested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("DiffViewer")
        layout = QVBoxLayout(self)

        self._summary = QLabel("No changes", self)
        self._summary.setAccessibleName("Change summary")
        layout.addWidget(self._summary)

        self._model = DiffTableModel(parent=self)
        self._table = QTableView(self)
        self._table.setAccessibleName("Changes")
        self._table.setAccessibleDescription("Every cell changed, with its value before and after")
        self._table.setModel(self._model)
        layout.addWidget(self._table, 1)

        controls = QHBoxLayout()
        self._undo = QPushButton("Undo", self)
        self._undo.setAccessibleName("Undo last fix")
        self._undo.setToolTip("Revert the most recent change (Ctrl+Z)")
        self._undo.setStatusTip("Revert the most recent change")
        self._redo = QPushButton("Redo", self)
        self._redo.setAccessibleName("Redo last undone fix")
        self._redo.setToolTip("Re-apply the change you just undid (Ctrl+Y)")
        self._redo.setStatusTip("Re-apply the change you just undid")
        self._undo.clicked.connect(self.undoRequested)
        self._redo.clicked.connect(self.redoRequested)
        controls.addStretch(1)
        controls.addWidget(self._undo)
        controls.addWidget(self._redo)
        layout.addLayout(controls)

    def set_changeset(self, changeset: Changeset) -> None:
        """Show ``changeset`` and update the summary/affected counts."""
        self._model.set_changeset(changeset)
        rows = changeset.affected_rows()
        self._summary.setText(f"{len(changeset.edits):,} cell edit(s) across {rows:,} row(s)")

    def set_undo_redo_enabled(self, *, can_undo: bool, can_redo: bool) -> None:
        """Reflect the command stack's availability."""
        self._undo.setEnabled(can_undo)
        self._redo.setEnabled(can_redo)
