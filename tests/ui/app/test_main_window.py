"""pytest-qt tests for the MainWindow shell and ImportDoctorApp theme bootstrap."""

from __future__ import annotations

from PySide6.QtGui import QAction

from importdoctor.constants import APP_NAME
from importdoctor.ui.app.main_window import MainWindow
from importdoctor.ui.themes.tokens import Theme


def test_main_window_hosts_dashboard(qtbot) -> None:
    window = MainWindow()
    qtbot.addWidget(window)
    assert window.windowTitle() == APP_NAME
    assert window.stack.currentWidget() is window.dashboard


def test_file_menu_open_triggers_open_request(qtbot) -> None:
    window = MainWindow()
    qtbot.addWidget(window)
    open_action = next(a for a in window.findChildren(QAction) if a.text() == "&Open…")
    with qtbot.waitSignal(window.openRequested, timeout=1000):
        open_action.trigger()


def test_dashboard_open_forwards_to_window(qtbot) -> None:
    window = MainWindow()
    qtbot.addWidget(window)
    with qtbot.waitSignal(window.openRequested, timeout=1000):
        window.dashboard.openFileRequested.emit()


def test_show_dashboard_switches_stack(qtbot) -> None:
    window = MainWindow()
    qtbot.addWidget(window)
    window.show_dashboard()
    assert window.stack.currentWidget() is window.dashboard


def test_navigation_switches_screens(qtbot) -> None:
    window = MainWindow()
    qtbot.addWidget(window)
    window.show_screen("validation")
    assert window.stack.currentWidget() is not window.dashboard
    window.show_screen("dashboard")
    assert window.stack.currentWidget() is window.dashboard


def test_view_commands_registered(qtbot) -> None:
    window = MainWindow()
    qtbot.addWidget(window)
    ids = {c.command_id for c in window.commands.all_commands()}
    assert {"view.dashboard", "view.validation", "view.duplicates", "view.rules"} <= ids
    # Running a navigation command switches the screen.
    window.commands.run("view.rules")
    assert window.stack.currentWidget() is not window.dashboard


def test_app_theme_manager_applies_stylesheet(qapp) -> None:
    # qapp is our ImportDoctorApp (see conftest qapp_cls); theme bootstrap ran at construction.
    assert qapp.theme_manager.resolved in (Theme.LIGHT, Theme.DARK, Theme.HIGH_CONTRAST)
    assert qapp.styleSheet()  # a stylesheet was applied


def test_theme_manager_switch_emits(qapp) -> None:
    manager = qapp.theme_manager
    received: list[str] = []
    manager.themeChanged.connect(received.append)
    resolved = manager.apply(Theme.DARK)
    assert resolved is Theme.DARK
    assert received and received[-1] == "dark"
    # Restore a neutral selection so later tests aren't affected by global app state.
    manager.apply(Theme.SYSTEM)


def test_file_menu_export_emits_signal(qtbot) -> None:
    window = MainWindow()
    qtbot.addWidget(window)
    export_action = next(
        a for a in window.findChildren(QAction) if a.text() == "&Export cleaned data…"
    )
    with qtbot.waitSignal(window.exportRequested, timeout=1000):
        export_action.trigger()


def test_tools_menu_prepare_emits_signal(qtbot) -> None:
    window = MainWindow()
    qtbot.addWidget(window)
    action = next(a for a in window.findChildren(QAction) if a.text() == "&Prepare for system…")
    with qtbot.waitSignal(window.prepareForSystemRequested, timeout=1000):
        action.trigger()


def test_tools_menu_normalize_headers_emits_signal(qtbot) -> None:
    window = MainWindow()
    qtbot.addWidget(window)
    action = next(a for a in window.findChildren(QAction) if a.text() == "&Normalize headers")
    with qtbot.waitSignal(window.normalizeHeadersRequested, timeout=1000):
        action.trigger()


def test_file_menu_session_actions_emit_signals(qtbot) -> None:
    window = MainWindow()
    qtbot.addWidget(window)
    save_action = next(a for a in window.findChildren(QAction) if a.text() == "&Save session…")
    open_action = next(a for a in window.findChildren(QAction) if a.text() == "Open &session…")
    with qtbot.waitSignal(window.saveSessionRequested, timeout=1000):
        save_action.trigger()
    with qtbot.waitSignal(window.openSessionRequested, timeout=1000):
        open_action.trigger()
