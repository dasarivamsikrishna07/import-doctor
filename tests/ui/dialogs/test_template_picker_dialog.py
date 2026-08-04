"""UI tests for the template picker dialog."""

from __future__ import annotations

from importdoctor.infrastructure.templates.builtin_catalog import BuiltinTemplateCatalog
from importdoctor.ui.dialogs.template_picker_dialog import TemplatePickerDialog


def _templates():
    return BuiltinTemplateCatalog().list()


def test_populates_grouped_by_category(qtbot) -> None:
    dialog = TemplatePickerDialog(_templates())
    qtbot.addWidget(dialog)
    categories = {
        dialog._tree.topLevelItem(i).text(0) for i in range(dialog._tree.topLevelItemCount())
    }
    assert {"Accounting", "CRM", "eCommerce", "HR"} <= categories


def test_selecting_a_template_enables_ok_and_reports_id(qtbot) -> None:
    dialog = TemplatePickerDialog(_templates())
    qtbot.addWidget(dialog)
    # find the first real (child) template item and select it
    group = dialog._tree.topLevelItem(0)
    child = group.child(0)
    dialog._tree.setCurrentItem(child)
    assert dialog.selected_template_id() is not None
    assert dialog._ok_button().isEnabled() is True


def test_search_filters_groups_and_children(qtbot) -> None:
    dialog = TemplatePickerDialog(_templates())
    qtbot.addWidget(dialog)
    dialog._search.setText("shopify")
    visible_categories = [
        dialog._tree.topLevelItem(i).text(0)
        for i in range(dialog._tree.topLevelItemCount())
        if not dialog._tree.topLevelItem(i).isHidden()
    ]
    assert visible_categories == ["eCommerce"]  # only the matching group remains


def test_double_click_accepts(qtbot) -> None:
    dialog = TemplatePickerDialog(_templates())
    qtbot.addWidget(dialog)
    child = dialog._tree.topLevelItem(0).child(0)
    dialog._on_double_click(child, 0)
    assert dialog.selected_template_id() is not None
    assert dialog.result() == dialog.DialogCode.Accepted
