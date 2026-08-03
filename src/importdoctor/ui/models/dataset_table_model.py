"""``DatasetTableModel``: a read-only ``QAbstractTableModel`` over a domain :class:`Dataset`.

Reads cells through the dataset port (name/index access), so it works over any adapter and stays
virtualized by the view. Never mutates the dataset.
"""

from __future__ import annotations

from PySide6.QtCore import (
    QAbstractTableModel,
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    Qt,
)

from importdoctor.domain.models.dataset import Dataset

_Index = QModelIndex | QPersistentModelIndex


class DatasetTableModel(QAbstractTableModel):
    """Exposes a :class:`Dataset` as a read-only table."""

    def __init__(self, dataset: Dataset | None = None, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._dataset = dataset
        self._columns = tuple(c.name for c in dataset.columns) if dataset is not None else ()

    def set_dataset(self, dataset: Dataset) -> None:
        """Replace the backing dataset (full reset)."""
        self.beginResetModel()
        self._dataset = dataset
        self._columns = tuple(c.name for c in dataset.columns)
        self.endResetModel()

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
        return section

    def data(self, index: _Index, role: int = Qt.ItemDataRole.DisplayRole) -> object:
        if not index.isValid() or self._dataset is None:
            return None
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        value = self._dataset.get(index.row(), self._columns[index.column()])
        return "" if value is None else str(value)
