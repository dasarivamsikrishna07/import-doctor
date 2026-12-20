"""Every interactive control must be announceable.

A screen reader reads a control's accessible name. Where none is set, Qt falls back to the
visible text — fine for a button labelled "Fix all", useless for a combo box or a table, which
have no text of their own and are simply announced as "combo box".

This suite walks the real widget tree of each screen rather than checking a list someone
maintains by hand, so a control added later is covered the day it appears.
"""

from __future__ import annotations

from collections.abc import Callable

import pytest
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QLineEdit,
    QListWidget,
    QSpinBox,
    QTableView,
    QTreeWidget,
    QWidget,
)
from pytestqt.qtbot import QtBot

from importdoctor.ui.views.bulk_action_bar import BulkActionBar
from importdoctor.ui.views.command_palette import CommandPalette
from importdoctor.ui.views.dashboard_view import DashboardView
from importdoctor.ui.views.data_grid_view import DataGridView
from importdoctor.ui.views.diff_view import DiffView
from importdoctor.ui.views.duplicate_review_view import DuplicateReviewView
from importdoctor.ui.views.issue_explorer_view import IssueExplorerView
from importdoctor.ui.views.mapping_view import MappingView
from importdoctor.ui.views.quality_dashboard_view import QualityDashboardView
from importdoctor.ui.views.rule_manager_view import RuleManagerView
from importdoctor.ui.views.task_center import TaskCenter
from importdoctor.ui.views.validation_view import ValidationView

#: Controls with no text of their own. A screen reader announces these as bare type names
#: unless they carry an accessible name, so they are the ones that actually matter.
_UNLABELLED_BY_NATURE = (QComboBox, QLineEdit, QTableView, QTreeWidget, QListWidget, QSpinBox)


def _task_center() -> TaskCenter:
    from importdoctor.ui.workers.task_manager import TaskManager

    return TaskCenter(TaskManager())


def _command_palette() -> CommandPalette:
    from importdoctor.ui.app.command_router import CommandRegistry

    return CommandPalette(CommandRegistry())


#: Screen factories, so a screen needing constructor arguments is still covered rather than
#: quietly dropped from the sweep.
_SCREENS: list[tuple[str, Callable[[], QWidget]]] = [
    ("BulkActionBar", BulkActionBar),
    ("CommandPalette", _command_palette),
    ("DashboardView", DashboardView),
    ("DataGridView", DataGridView),
    ("DiffView", DiffView),
    ("DuplicateReviewView", DuplicateReviewView),
    ("IssueExplorerView", IssueExplorerView),
    ("MappingView", MappingView),
    ("QualityDashboardView", QualityDashboardView),
    ("RuleManagerView", RuleManagerView),
    ("TaskCenter", _task_center),
    ("ValidationView", ValidationView),
]


def _describe(widget: QWidget) -> str:
    return f"{type(widget).__name__}(objectName={widget.objectName()!r})"


@pytest.mark.parametrize(("name", "make"), _SCREENS, ids=[n for n, _ in _SCREENS])
def test_controls_without_their_own_text_are_named(
    qtbot: QtBot, name: str, make: Callable[[], QWidget]
) -> None:
    screen = make()
    qtbot.addWidget(screen)

    unnamed = [
        _describe(widget)
        for kind in _UNLABELLED_BY_NATURE
        for widget in screen.findChildren(kind)
        if not widget.accessibleName()
    ]

    assert unnamed == [], f"{name} has unnamed controls: {unnamed}"


@pytest.mark.parametrize(("name", "make"), _SCREENS, ids=[n for n, _ in _SCREENS])
def test_checkboxes_are_named(qtbot: QtBot, name: str, make: Callable[[], QWidget]) -> None:
    """A checkbox reads its label, but the label is often a fragment without context."""
    screen = make()
    qtbot.addWidget(screen)

    unnamed = [
        _describe(box)
        for box in screen.findChildren(QCheckBox)
        if not box.accessibleName() and not box.text()
    ]

    assert unnamed == []


def test_action_buttons_explain_themselves_in_the_status_bar(qtbot: QtBot) -> None:
    """A status tip is what a keyboard user reads when focus lands on a control.

    There were none anywhere in the application before this.
    """
    from PySide6.QtWidgets import QPushButton

    for name, make in (
        ("BulkActionBar", BulkActionBar),
        ("DiffView", DiffView),
        ("DuplicateReviewView", DuplicateReviewView),
        ("TaskCenter", _task_center),
    ):
        screen = make()
        qtbot.addWidget(screen)

        buttons = screen.findChildren(QPushButton)
        assert buttons, f"{name} has no buttons to check"
        assert all(button.statusTip() for button in buttons), (
            f"{name} has a button with no status tip"
        )


def test_no_button_label_eats_an_ampersand() -> None:
    """Qt treats a lone "&" as a mnemonic marker and does not draw it.

    "Apply & validate" rendered as "Apply  validate" -- the character gone and a stray double
    space left behind. A literal ampersand has to be written "&&".
    """
    import re
    from pathlib import Path

    ui_root = Path(__file__).resolve().parents[2] / "src" / "importdoctor" / "ui"
    # A single & that is neither doubled nor a mnemonic on a letter directly after a quote or
    # space at the start of the label -- i.e. one sitting between words, as a conjunction.
    conjunction = re.compile(r'"[^"\n]*\w\s&\s\w[^"\n]*"')
    offenders: list[str] = []
    for path in sorted(ui_root.rglob("*.py")):
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if "&&" in line:
                continue
            if conjunction.search(line):
                offenders.append(f"{path.name}:{number}: {line.strip()}")
    assert offenders == [], "write '&&' for a literal ampersand:\n" + "\n".join(offenders)
