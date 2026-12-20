"""UI tests for the template picker dialog."""

from __future__ import annotations

from PySide6.QtWidgets import QTreeWidget, QTreeWidgetItem
from pytestqt.qtbot import QtBot

from importdoctor.domain.models.template import Template
from importdoctor.infrastructure.templates.builtin_catalog import BuiltinTemplateCatalog
from importdoctor.ui.dialogs.template_picker_dialog import TemplatePickerDialog


def _templates() -> tuple[Template, ...]:
    return BuiltinTemplateCatalog().list()


def _top_level(tree: QTreeWidget, index: int) -> QTreeWidgetItem:
    item = tree.topLevelItem(index)
    assert item is not None
    return item


def _child(item: QTreeWidgetItem, index: int) -> QTreeWidgetItem:
    child = item.child(index)
    assert child is not None
    return child


def test_populates_grouped_by_category(qtbot: QtBot) -> None:
    dialog = TemplatePickerDialog(_templates())
    qtbot.addWidget(dialog)
    categories = {
        _top_level(dialog._tree, i).text(0) for i in range(dialog._tree.topLevelItemCount())
    }
    assert {"Accounting", "CRM", "eCommerce", "HR"} <= categories


def test_selecting_a_template_enables_ok_and_reports_id(qtbot: QtBot) -> None:
    dialog = TemplatePickerDialog(_templates())
    qtbot.addWidget(dialog)
    # find the first real (child) template item and select it
    group = _top_level(dialog._tree, 0)
    child = _child(group, 0)
    dialog._tree.setCurrentItem(child)
    assert dialog.selected_template_id() is not None
    assert dialog._ok_button().isEnabled() is True


def test_search_filters_groups_and_children(qtbot: QtBot) -> None:
    dialog = TemplatePickerDialog(_templates())
    qtbot.addWidget(dialog)
    dialog._search.setText("shopify")
    visible_categories = [
        _top_level(dialog._tree, i).text(0)
        for i in range(dialog._tree.topLevelItemCount())
        if not _top_level(dialog._tree, i).isHidden()
    ]
    assert visible_categories == ["eCommerce"]  # only the matching group remains


def test_double_click_accepts(qtbot: QtBot) -> None:
    dialog = TemplatePickerDialog(_templates())
    qtbot.addWidget(dialog)
    child = _child(_top_level(dialog._tree, 0), 0)
    dialog._on_double_click(child, 0)
    assert dialog.selected_template_id() is not None
    assert dialog.result() == dialog.DialogCode.Accepted
