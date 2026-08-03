"""pytest-qt tests for the DashboardView."""

from __future__ import annotations

from importdoctor.domain.models.session import SourceRef
from importdoctor.ui.views.dashboard_view import DashboardView


def _ref(path: str, name: str) -> SourceRef:
    return SourceRef(path=path, size_bytes=10, mtime=0.0, format="csv", display_name=name)


def test_set_recent_populates_list(qtbot) -> None:
    view = DashboardView()
    qtbot.addWidget(view)
    view.set_recent([_ref("/data/a.csv", "a.csv"), _ref("/data/b.csv", "b.csv")])
    assert view._recent.count() == 2
    assert view._recent.item(0).text() == "a.csv"


def test_set_recent_replaces_previous(qtbot) -> None:
    view = DashboardView()
    qtbot.addWidget(view)
    view.set_recent([_ref("/data/a.csv", "a.csv")])
    view.set_recent([_ref("/data/b.csv", "b.csv")])
    assert view._recent.count() == 1
    assert view._recent.item(0).text() == "b.csv"


def test_open_button_emits_signal(qtbot) -> None:
    view = DashboardView()
    qtbot.addWidget(view)
    with qtbot.waitSignal(view.openFileRequested, timeout=1000):
        view._open_button.click()


def test_import_button_emits_signal(qtbot) -> None:
    view = DashboardView()
    qtbot.addWidget(view)
    with qtbot.waitSignal(view.importRequested, timeout=1000):
        view._import_button.click()


def test_recent_activation_emits_path(qtbot) -> None:
    view = DashboardView()
    qtbot.addWidget(view)
    view.set_recent([_ref("/data/a.csv", "a.csv")])
    with qtbot.waitSignal(view.recentActivated, timeout=1000) as blocker:
        view._recent.itemActivated.emit(view._recent.item(0))
    assert blocker.args == ["/data/a.csv"]


def test_set_health_updates_panel(qtbot) -> None:
    view = DashboardView()
    qtbot.addWidget(view)
    view.set_health(None)  # empty state should not raise
    assert view._health._score_label.text() == "N/A"
