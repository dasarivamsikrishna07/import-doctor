"""``DataGridView``: shows the parsed dataset with Validate / Export actions.

A thin shell over :class:`DatasetTableModel` (virtualized). It renders the imported rows and
emits intent (validate, export) — the controller drives the services. No business logic.
"""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from importdoctor.domain.models.dataset import Dataset
from importdoctor.domain.models.issue import Issue
from importdoctor.ui.models.dataset_table_model import DatasetTableModel


class DataGridView(QWidget):
    """Displays imported data and offers Validate / Export."""

    validateRequested = Signal()
    exportRequested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("DataGrid")
        layout = QVBoxLayout(self)

        self._summary = QLabel("No file open", self)
        self._summary.setAccessibleName("Open file summary")
        layout.addWidget(self._summary)

        self._model = DatasetTableModel(parent=self)
        self._table = QTableView(self)
        # Columns used to keep their default width, so content truncated while a wide empty
        # band sat to the right of the last column. Size to the content, then let the last
        # column absorb whatever is left.
        header = self._table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setStretchLastSection(True)
        self._table.setAlternatingRowColors(True)
        self._table.setModel(self._model)
        self._table.setAccessibleName("Imported data")
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        layout.addWidget(self._table, 1)

        actions = QHBoxLayout()
        self._validate = QPushButton("Validate", self)
        self._export = QPushButton("Export…", self)
        self._validate.clicked.connect(self.validateRequested)
        self._export.clicked.connect(self.exportRequested)
        self._validate.setEnabled(False)
        self._export.setEnabled(False)
        actions.addStretch(1)
        actions.addWidget(self._validate)
        actions.addWidget(self._export)
        layout.addLayout(actions)

    def set_dataset(self, dataset: Dataset, *, source_name: str = "") -> None:
        """Render ``dataset`` and enable the actions."""
        self._model.set_dataset(dataset)
        cols = len(dataset.columns)
        name = f"{source_name}: " if source_name else ""
        self._summary.setText(f"{name}{dataset.n_rows():,} rows x {cols} columns")
        self._validate.setEnabled(True)
        self._export.setEnabled(True)

    def highlight_issues(self, issues: Sequence[Issue]) -> None:
        """Color problem cells (by severity) and set per-cell rule tooltips."""
        self._model.set_issues(issues)

    def mark_fixed(self, cells: Sequence[tuple[int, str]]) -> None:
        """Flag cells as just-fixed (green); their problem highlight is removed."""
        self._model.mark_fixed(cells)

    def clear_fixed(self) -> None:
        """Clear the just-fixed markers (e.g. when a fresh run starts)."""
        self._model.clear_fixed()

    def scroll_to_cell(self, row: int, column: str) -> None:
        """Select and scroll the table to ``(row, column)`` (jump-to-cell from an issue)."""
        col_index = self._model.column_index(column)
        if col_index is None:
            return
        index = self._model.index(row, col_index)
        if index.isValid():
            self._table.setCurrentIndex(index)
            self._table.scrollTo(index, QAbstractItemView.ScrollHint.PositionAtCenter)
