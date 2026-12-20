"""Tests for the DatasetTableModel issue/fixed overlay (view-only highlighting)."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor

from importdoctor.domain.models.issue import Issue, Location, LocationScope, Severity
from importdoctor.ui.models.dataset_table_model import (
    _FIXED_COLOR,
    _SEVERITY_COLOR,
    DatasetTableModel,
)
from tests.fakes.fake_dataset import FakeDataset

_BG = Qt.ItemDataRole.BackgroundRole
_TIP = Qt.ItemDataRole.ToolTipRole


def _model() -> DatasetTableModel:
    ds = FakeDataset(["name", "email"], [["a", "x"], ["b", "y"]])
    return DatasetTableModel(ds)


def _cell(rule: str, sev: Severity, row: int, col: str) -> Issue:
    return Issue(rule, sev, "msg", Location(LocationScope.CELL, row, col))


def _bg(model: DatasetTableModel, row: int, col: int) -> QColor | None:
    brush = model.data(model.index(row, col), _BG)
    if brush is None:
        return None
    assert isinstance(brush, QBrush)
    return brush.color()


def test_cell_highlight_by_severity() -> None:
    m = _model()
    m.set_issues([_cell("r", Severity.ERROR, 0, "name"), _cell("r", Severity.WARNING, 1, "email")])
    assert _bg(m, 0, 0) == _SEVERITY_COLOR[Severity.ERROR]
    assert _bg(m, 1, 1) == _SEVERITY_COLOR[Severity.WARNING]
    assert _bg(m, 0, 1) is None  # clean cell


def test_worst_severity_wins_per_cell() -> None:
    m = _model()
    m.set_issues([_cell("a", Severity.WARNING, 0, "name"), _cell("b", Severity.ERROR, 0, "name")])
    assert _bg(m, 0, 0) == _SEVERITY_COLOR[Severity.ERROR]


def test_tooltip_shows_rule_and_message() -> None:
    m = _model()
    m.set_issues([_cell("whitespace.trim", Severity.WARNING, 0, "name")])
    assert m.data(m.index(0, 0), _TIP) == "whitespace.trim: msg"
    assert m.data(m.index(0, 1), _TIP) is None


def test_fixed_cells_green_and_clear() -> None:
    m = _model()
    m.set_issues([_cell("r", Severity.ERROR, 0, "name")])
    m.mark_fixed([(0, "name")])
    assert _bg(m, 0, 0) == _FIXED_COLOR  # fixed overrides the former problem color
    m.clear_fixed()
    assert _bg(m, 0, 0) is None  # green removed; cell had its problem cleared by mark_fixed


def test_reflagged_cell_loses_fixed_state() -> None:
    m = _model()
    m.mark_fixed([(0, "name")])
    assert _bg(m, 0, 0) == _FIXED_COLOR
    m.set_issues([_cell("r", Severity.ERROR, 0, "name")])  # re-flagged
    assert _bg(m, 0, 0) == _SEVERITY_COLOR[Severity.ERROR]


def test_row_and_column_scoped_highlight() -> None:
    m = _model()
    m.set_issues(
        [
            Issue("dup", Severity.WARNING, "m", Location(LocationScope.ROW, row=1)),
            Issue("col", Severity.ERROR, "m", Location(LocationScope.COLUMN, column="email")),
        ]
    )
    assert _bg(m, 1, 0) == _SEVERITY_COLOR[Severity.WARNING]  # whole row 1
    assert _bg(m, 0, 1) == _SEVERITY_COLOR[Severity.ERROR]  # whole 'email' column


def test_set_dataset_clears_overlay() -> None:
    m = _model()
    m.set_issues([_cell("r", Severity.ERROR, 0, "name")])
    m.set_dataset(FakeDataset(["name", "email"], [["a", "x"]]))
    assert _bg(m, 0, 0) is None


def test_column_index() -> None:
    m = _model()
    assert m.column_index("email") == 1
    assert m.column_index("nope") is None


def test_overlay_never_mutates_dataset() -> None:
    ds = FakeDataset(["name"], [["a"]])
    m = DatasetTableModel(ds)
    m.set_issues([_cell("r", Severity.ERROR, 0, "name")])
    m.mark_fixed([(0, "name")])
    assert ds.get(0, "name") == "a"  # highlighting is presentation-only
