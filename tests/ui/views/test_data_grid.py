"""Tests for the DataGridView."""

from __future__ import annotations

from importdoctor.ui.views.data_grid_view import DataGridView


class _FakeDataset:
    def __init__(self) -> None:
        from importdoctor.domain.models.column import ColumnSpec

        self._cols = (ColumnSpec(name="name", index=0), ColumnSpec(name="age", index=1))
        self._rows = [["alice", "30"], ["bob", "25"]]

    @property
    def columns(self):
        return self._cols

    def n_rows(self) -> int:
        return len(self._rows)

    def get(self, row, col):
        idx = col if isinstance(col, int) else [c.name for c in self._cols].index(col)
        return self._rows[row][idx]


def test_empty_state(qtbot) -> None:
    view = DataGridView()
    qtbot.addWidget(view)
    assert view._validate.isEnabled() is False
    assert view._export.isEnabled() is False


def test_set_dataset_renders_and_enables(qtbot) -> None:
    view = DataGridView()
    qtbot.addWidget(view)
    view.set_dataset(_FakeDataset(), source_name="people.csv")
    assert view._model.rowCount() == 2
    assert "2 rows x 2 columns" in view._summary.text()
    assert view._validate.isEnabled() is True
    assert view._export.isEnabled() is True


def test_validate_and_export_signals(qtbot) -> None:
    view = DataGridView()
    qtbot.addWidget(view)
    view.set_dataset(_FakeDataset())
    with qtbot.waitSignal(view.validateRequested, timeout=1000):
        view._validate.click()
    with qtbot.waitSignal(view.exportRequested, timeout=1000):
        view._export.click()
