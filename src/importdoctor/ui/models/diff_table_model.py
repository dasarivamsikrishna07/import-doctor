"""``DiffTableModel``: a ``QAbstractTableModel`` over a :class:`Changeset` (before/after edits).

Renders one row per :class:`CellEdit` (row, column, old → new, kind) for the diff viewer. The
``FixType`` is exposed via a role so the view can color-code changes. Read-only.
"""

from __future__ import annotations

from PySide6.QtCore import (
    QAbstractTableModel,
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    Qt,
)

from importdoctor.domain.models.fix import Changeset

_Index = QModelIndex | QPersistentModelIndex

_HEADERS = ("Row", "Column", "Old value", "New value", "Change")

FixTypeRole = Qt.ItemDataRole.UserRole + 1


class DiffTableModel(QAbstractTableModel):
    """Lists the cell edits in a changeset."""

    def __init__(self, changeset: Changeset | None = None, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._edits = list(changeset.edits) if changeset is not None else []

    def set_changeset(self, changeset: Changeset) -> None:
        """Replace the displayed changeset (full reset)."""
        self.beginResetModel()
        self._edits = list(changeset.edits)
        self.endResetModel()

    def rowCount(self, parent: _Index | None = None) -> int:
        if parent is not None and parent.isValid():
            return 0
        return len(self._edits)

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
        edit = self._edits[index.row()]
        if role == FixTypeRole:
            return edit.fix_type.value
        if role == Qt.ItemDataRole.DisplayRole:
            return (
                str(edit.ref.row),
                edit.ref.column,
                "" if edit.old_value is None else str(edit.old_value),
                "" if edit.new_value is None else str(edit.new_value),
                edit.fix_type.value,
            )[index.column()]
        return None
