"""Tests for the accessibility helpers (names, tab order, font scaling)."""

from __future__ import annotations

from PySide6.QtWidgets import QApplication, QPushButton, QWidget
from pytestqt.qtbot import QtBot

from importdoctor.ui.a11y import (
    FONT_SCALE_MAX,
    FONT_SCALE_MIN,
    apply_font_scale,
    set_accessible,
    set_tab_order,
)


def test_set_accessible_name_and_description(qtbot: QtBot) -> None:
    w = QPushButton()
    qtbot.addWidget(w)
    set_accessible(w, "Open file", "Choose a source file to import")
    assert w.accessibleName() == "Open file"
    assert w.accessibleDescription() == "Choose a source file to import"


def test_set_tab_order_does_not_raise(qtbot: QtBot) -> None:
    parent = QWidget()
    qtbot.addWidget(parent)
    a, b, c = QPushButton(parent), QPushButton(parent), QPushButton(parent)
    set_tab_order([a, b, c])  # smoke: explicit order applied without error


def test_apply_font_scale_absolute(qapp: QApplication) -> None:
    applied = apply_font_scale(qapp, 1.5, base_point_size=10.0)
    assert applied == 1.5
    assert qapp.font().pointSizeF() == 15.0
    # Absolute sizing: applying again with the same scale does not compound.
    apply_font_scale(qapp, 1.5, base_point_size=10.0)
    assert qapp.font().pointSizeF() == 15.0


def test_apply_font_scale_clamps(qapp: QApplication) -> None:
    assert apply_font_scale(qapp, 5.0) == FONT_SCALE_MAX
    assert apply_font_scale(qapp, 0.1) == FONT_SCALE_MIN
    apply_font_scale(qapp, 1.0)  # restore
