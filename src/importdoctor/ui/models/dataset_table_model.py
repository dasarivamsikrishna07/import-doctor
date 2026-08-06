"""``DatasetTableModel``: a read-only ``QAbstractTableModel`` over a domain :class:`Dataset`.

Reads cells through the dataset port (name/index access), so it works over any adapter and stays
virtualized by the view. Never mutates the dataset. A **view-only overlay** (issue severities +
recently-fixed cells) drives per-cell background color and tooltips — it is presentation state, not
data: highlighting never reads or writes the dataset's values.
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
from PySide6.QtGui import QBrush, QColor

from importdoctor.domain.models.dataset import Dataset
from importdoctor.domain.models.issue import Issue, LocationScope, Severity
from importdoctor.ui.display import row_number

_Index = QModelIndex | QPersistentModelIndex

# Translucent so they read on both light and dark themes.
_SEVERITY_COLOR: dict[Severity, QColor] = {
    Severity.ERROR: QColor(220, 50, 50, 60),
    Severity.WARNING: QColor(230, 160, 30, 60),
    Severity.INFO: QColor(70, 130, 200, 45),
}
_FIXED_COLOR = QColor(60, 180, 90, 70)


class DatasetTableModel(QAbstractTableModel):
    """Exposes a :class:`Dataset` as a read-only table with an issue/fixed overlay."""

    def __init__(self, dataset: Dataset | None = None, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._dataset = dataset
        self._columns = tuple(c.name for c in dataset.columns) if dataset is not None else ()
        self._index_of: dict[str, int] = {name: i for i, name in enumerate(self._columns)}
        self._cell_sev: dict[tuple[int, str], Severity] = {}
        self._cell_msg: dict[tuple[int, str], str] = {}
        self._row_sev: dict[int, Severity] = {}
        self._col_sev: dict[str, Severity] = {}
        self._fixed: set[tuple[int, str]] = set()

    def set_dataset(self, dataset: Dataset) -> None:
        """Replace the backing dataset (full reset) and clear the overlay."""
        self.beginResetModel()
        self._dataset = dataset
        self._columns = tuple(c.name for c in dataset.columns)
        self._index_of = {name: i for i, name in enumerate(self._columns)}
        self._clear_overlay()
        self.endResetModel()

    # --- overlay -----------------------------------------------------------------------------

    def set_issues(self, issues: Sequence[Issue]) -> None:
        """Rebuild the problem overlay (cell/row/column highlights + tooltips) from ``issues``."""
        self._cell_sev.clear()
        self._cell_msg.clear()
        self._row_sev.clear()
        self._col_sev.clear()
        for issue in issues:
            loc = issue.location
            tip = f"{issue.rule_id}: {issue.message}"
            if loc.scope is LocationScope.CELL and loc.row is not None and loc.column is not None:
                key = (loc.row, loc.column)
                self._cell_sev[key] = _escalate(self._cell_sev.get(key), issue.severity)
                self._cell_msg.setdefault(key, tip)
                self._fixed.discard(key)  # a re-flagged cell is no longer "cleanly fixed"
            elif loc.scope is LocationScope.ROW and loc.row is not None:
                self._row_sev[loc.row] = _escalate(self._row_sev.get(loc.row), issue.severity)
            elif loc.scope is LocationScope.COLUMN and loc.column is not None:
                self._col_sev[loc.column] = _escalate(self._col_sev.get(loc.column), issue.severity)
        self._emit_repaint()

    def mark_fixed(self, cells: Sequence[tuple[int, str]]) -> None:
        """Mark cells as just-fixed (green) and drop their problem highlight."""
        for cell in cells:
            self._fixed.add(cell)
            self._cell_sev.pop(cell, None)
            self._cell_msg.pop(cell, None)
        self._emit_repaint()

    def clear_fixed(self) -> None:
        """Clear the just-fixed (green) markers."""
        self._fixed.clear()
        self._emit_repaint()

    def column_index(self, name: str) -> int | None:
        return self._index_of.get(name)

    def _clear_overlay(self) -> None:
        self._cell_sev.clear()
        self._cell_msg.clear()
        self._row_sev.clear()
        self._col_sev.clear()
        self._fixed.clear()

    def _emit_repaint(self) -> None:
        if self._dataset is None or not self._columns or self._dataset.n_rows() == 0:
            return
        top_left = self.index(0, 0)
        bottom_right = self.index(self._dataset.n_rows() - 1, len(self._columns) - 1)
        self.dataChanged.emit(
            top_left,
            bottom_right,
            [Qt.ItemDataRole.BackgroundRole, Qt.ItemDataRole.ToolTipRole],
        )

    def _severity_at(self, row: int, column: str) -> Severity | None:
        cell = self._cell_sev.get((row, column))
        return _worst(_worst(cell, self._row_sev.get(row)), self._col_sev.get(column))

    # --- QAbstractTableModel -----------------------------------------------------------------

    def rowCount(self, parent: _Index | None = None) -> int:
        if (parent is not None and parent.isValid()) or self._dataset is None:
            return 0
        return self._dataset.n_rows()

    def columnCount(self, parent: _Index | None = None) -> int:
        if parent is not None and parent.isValid():
            return 0
        return len(self._columns)

    def headerData(
        self,
        section: int,
        orientation: Qt.Orientation,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> object:
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation is Qt.Orientation.Horizontal:
            return self._columns[section]
        return row_number(section)

    def data(self, index: _Index, role: int = Qt.ItemDataRole.DisplayRole) -> object:
        if not index.isValid() or self._dataset is None:
            return None
        row = index.row()
        column = self._columns[index.column()]
        if role == Qt.ItemDataRole.DisplayRole:
            value = self._dataset.get(row, column)
            return "" if value is None else str(value)
        if role == Qt.ItemDataRole.BackgroundRole:
            if (row, column) in self._fixed:
                return QBrush(_FIXED_COLOR)
            severity = self._severity_at(row, column)
            return QBrush(_SEVERITY_COLOR[severity]) if severity is not None else None
        if role == Qt.ItemDataRole.ToolTipRole:
            return self._cell_msg.get((row, column))
        return None


def _escalate(current: Severity | None, candidate: Severity) -> Severity:
    """Return the higher-rank severity (used when accumulating a non-null candidate)."""
    if current is None or candidate.rank >= current.rank:
        return candidate
    return current


def _worst(current: Severity | None, candidate: Severity | None) -> Severity | None:
    """Return the higher-rank of two possibly-``None`` severities (used for cell/row/column mix)."""
    if current is None:
        return candidate
    if candidate is None:
        return current
    return current if current.rank >= candidate.rank else candidate
