"""pytest-qt tests for the DashboardView."""

from __future__ import annotations

from pytestqt.qtbot import QtBot

from importdoctor.domain.models.session import SourceRef
from importdoctor.ui.views.dashboard_view import DashboardView


def _ref(path: str, name: str) -> SourceRef:
    return SourceRef(path=path, size_bytes=10, mtime=0.0, format="csv", display_name=name)


def test_set_recent_populates_list(qtbot: QtBot) -> None:
    view = DashboardView()
    qtbot.addWidget(view)
    view.set_recent([_ref("/data/a.csv", "a.csv"), _ref("/data/b.csv", "b.csv")])
    assert view._recent.count() == 2
    assert view._recent.item(0).text() == "a.csv"


def test_set_recent_replaces_previous(qtbot: QtBot) -> None:
    view = DashboardView()
    qtbot.addWidget(view)
    view.set_recent([_ref("/data/a.csv", "a.csv")])
    view.set_recent([_ref("/data/b.csv", "b.csv")])
    assert view._recent.count() == 1
    assert view._recent.item(0).text() == "b.csv"


def test_open_button_emits_signal(qtbot: QtBot) -> None:
    view = DashboardView()
    qtbot.addWidget(view)
    with qtbot.waitSignal(view.openFileRequested, timeout=1000):
        view._open_button.click()


def test_there_is_one_way_to_open_a_file(qtbot: QtBot) -> None:
    """The dashboard used to carry an "Import data..." button wired to the same action.

    Two differently-named controls doing exactly the same thing is a question the user has to
    answer before they can start.
    """
    from PySide6.QtWidgets import QPushButton

    view = DashboardView()
    qtbot.addWidget(view)

    labels = [button.text() for button in view.findChildren(QPushButton)]

    assert labels == ["Open a file…"]


def test_recent_activation_emits_path(qtbot: QtBot) -> None:
    view = DashboardView()
    qtbot.addWidget(view)
    view.set_recent([_ref("/data/a.csv", "a.csv")])
    with qtbot.waitSignal(view.recentActivated, timeout=1000) as blocker:
        view._recent.itemActivated.emit(view._recent.item(0))
    assert blocker.args == ["/data/a.csv"]


def test_set_health_updates_panel(qtbot: QtBot) -> None:
    view = DashboardView()
    qtbot.addWidget(view)
    view.set_health(None)  # empty state should not raise
    assert view._health._score_label.text() == "N/A"
