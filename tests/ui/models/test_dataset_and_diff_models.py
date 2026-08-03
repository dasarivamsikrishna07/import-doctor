"""Tests for the dataset table model and diff table model."""

from __future__ import annotations

from PySide6.QtCore import Qt

from importdoctor.domain.models.fix import CellEdit, Changeset, FixType
from importdoctor.domain.models.issue import CellRef
from importdoctor.ui.models.dataset_table_model import DatasetTableModel
from importdoctor.ui.models.diff_table_model import DiffTableModel, FixTypeRole
from importdoctor.ui.themes.tokens import Theme  # noqa: F401 - ensures ui import graph is healthy


class _FakeDataset:
    def __init__(self) -> None:
        from importdoctor.domain.models.column import ColumnSpec

        self._cols = (ColumnSpec(name="name", index=0), ColumnSpec(name="age", index=1))
        self._rows = [["alice", "30"], ["bob", None]]

    @property
    def columns(self):
        return self._cols

    def n_rows(self) -> int:
        return len(self._rows)

    def get(self, row, col):
        idx = col if isinstance(col, int) else [c.name for c in self._cols].index(col)
        return self._rows[row][idx]


def test_dataset_model_dimensions_and_data(qtbot) -> None:
    model = DatasetTableModel(_FakeDataset())
    assert model.rowCount() == 2
    assert model.columnCount() == 2
    assert model.data(model.index(0, 0), Qt.ItemDataRole.DisplayRole) == "alice"
    assert model.data(model.index(1, 1), Qt.ItemDataRole.DisplayRole) == ""  # None -> ""


def test_dataset_model_header() -> None:
    model = DatasetTableModel(_FakeDataset())
    assert model.headerData(1, Qt.Orientation.Horizontal, Qt.ItemDataRole.DisplayRole) == "age"


def test_dataset_model_empty_without_dataset() -> None:
    model = DatasetTableModel()
    assert model.rowCount() == 0
    assert model.columnCount() == 0


def _changeset() -> Changeset:
    return Changeset(
        edits=(
            CellEdit(CellRef(0, "name"), " alice ", "alice", FixType.TRIM),
            CellEdit(CellRef(1, "age"), None, "0", FixType.FILL),
        )
    )


def test_diff_model_rows_and_roles() -> None:
    model = DiffTableModel(_changeset())
    assert model.rowCount() == 2
    assert model.data(model.index(0, 1), Qt.ItemDataRole.DisplayRole) == "name"
    assert model.data(model.index(0, 0), FixTypeRole) == "trim"


def test_diff_model_set_changeset() -> None:
    model = DiffTableModel()
    assert model.rowCount() == 0
    model.set_changeset(_changeset())
    assert model.rowCount() == 2
