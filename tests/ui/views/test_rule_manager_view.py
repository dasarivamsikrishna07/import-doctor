"""UI tests for RuleManagerView (populate, toggle, param editing, signals, search)."""

from __future__ import annotations

from PySide6.QtWidgets import QTreeWidget, QTreeWidgetItem
from pytestqt.qtbot import QtBot

from importdoctor.application.services.rule_config_service import RuleParamView, RuleView
from importdoctor.ui.views.rule_manager_view import RuleManagerView


def _top_level(tree: QTreeWidget, index: int) -> QTreeWidgetItem:
    item = tree.topLevelItem(index)
    assert item is not None
    return item


def _views() -> tuple[RuleView, ...]:
    return (
        RuleView(
            rule_id="whitespace.trim",
            title="Trim Whitespace",
            description="Trims surrounding whitespace.",
            severity="warning",
            dimension="validity",
            scope="cell",
            enabled=True,
            enabled_by_default=True,
            has_fixer=True,
            params=(),
        ),
        RuleView(
            rule_id="completeness.required_missing",
            title="Required Value",
            description="Flags empty required cells.",
            severity="error",
            dimension="completeness",
            scope="cell",
            enabled=True,
            enabled_by_default=True,
            has_fixer=False,
            params=(
                RuleParamView(
                    name="required_columns",
                    label="Required columns",
                    help="Columns that must not be blank.",
                    type_name="collection",
                    value=(),
                    default=(),
                    minimum=None,
                    maximum=None,
                    choices=None,
                ),
            ),
        ),
    )


def test_populate_lists_all_rules(qtbot: QtBot) -> None:
    view = RuleManagerView()
    qtbot.addWidget(view)
    view.set_rules(_views())
    assert view._tree.topLevelItemCount() == 2
    assert view.enabled_ids() == {"whitespace.trim", "completeness.required_missing"}


def test_toggle_updates_enabled_ids(qtbot: QtBot) -> None:
    view = RuleManagerView()
    qtbot.addWidget(view)
    view.set_rules(_views())
    view.set_rule_enabled("whitespace.trim", False)
    assert "whitespace.trim" not in view.enabled_ids()
    view.set_rule_enabled("whitespace.trim", True)
    assert "whitespace.trim" in view.enabled_ids()


def test_collection_param_editor_updates_working_copy(qtbot: QtBot) -> None:
    view = RuleManagerView()
    qtbot.addWidget(view)
    view.set_rules(_views())
    # select the required-field rule so its editor is built
    view._tree.setCurrentItem(_top_level(view._tree, 1))
    # find the line edit built for the collection param and type into it
    from PySide6.QtWidgets import QLineEdit

    edit = view._form_host.findChild(QLineEdit)
    assert edit is not None
    edit.setText("email, name")
    assert view.params()["completeness.required_missing"]["required_columns"] == ("email", "name")


def test_buttons_emit_signals(qtbot: QtBot) -> None:
    view = RuleManagerView()
    qtbot.addWidget(view)
    view.set_rules(_views())
    for button, signal in (
        (view._save, view.saveRequested),
        (view._cancel, view.cancelRequested),
        (view._reset, view.resetRequested),
        (view._revalidate, view.revalidateRequested),
    ):
        with qtbot.waitSignal(signal, timeout=1000):
            button.click()


def test_search_filters_rows(qtbot: QtBot) -> None:
    view = RuleManagerView()
    qtbot.addWidget(view)
    view.set_rules(_views())
    view._search.setText("required")
    hidden = [_top_level(view._tree, i).isHidden() for i in range(view._tree.topLevelItemCount())]
    assert hidden == [True, False]  # only the "Required Value" row remains visible


def test_set_busy_toggles_progress(qtbot: QtBot) -> None:
    view = RuleManagerView()
    qtbot.addWidget(view)
    view.set_busy(True)
    assert view._progress.maximum() == 0  # indeterminate ("busy") mode
    view.set_busy(False)
    assert view._progress.maximum() == 1  # determinate/idle
