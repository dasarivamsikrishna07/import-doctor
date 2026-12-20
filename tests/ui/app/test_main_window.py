"""pytest-qt tests for the MainWindow shell and ImportDoctorApp theme bootstrap."""

from __future__ import annotations

import sys

from PySide6.QtGui import QAction
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

from importdoctor.constants import APP_NAME
from importdoctor.ui.app.application import ImportDoctorApp
from importdoctor.ui.app.main_window import MainWindow
from importdoctor.ui.themes.tokens import Theme


def test_main_window_hosts_dashboard(qtbot: QtBot) -> None:
    window = MainWindow()
    qtbot.addWidget(window)
    assert window.windowTitle() == APP_NAME
    assert window.stack.currentWidget() is window.dashboard


def test_file_menu_open_triggers_open_request(qtbot: QtBot) -> None:
    window = MainWindow()
    qtbot.addWidget(window)
    open_action = next(a for a in window.findChildren(QAction) if a.text() == "&Open…")
    with qtbot.waitSignal(window.openRequested, timeout=1000):
        open_action.trigger()


def test_dashboard_open_forwards_to_window(qtbot: QtBot) -> None:
    window = MainWindow()
    qtbot.addWidget(window)
    with qtbot.waitSignal(window.openRequested, timeout=1000):
        window.dashboard.openFileRequested.emit()


def test_show_dashboard_switches_stack(qtbot: QtBot) -> None:
    window = MainWindow()
    qtbot.addWidget(window)
    window.show_dashboard()
    assert window.stack.currentWidget() is window.dashboard


def test_navigation_switches_screens(qtbot: QtBot) -> None:
    window = MainWindow()
    qtbot.addWidget(window)
    window.show_screen("validation")
    assert window.stack.currentWidget() is not window.dashboard
    window.show_screen("dashboard")
    assert window.stack.currentWidget() is window.dashboard


def test_view_commands_registered(qtbot: QtBot) -> None:
    window = MainWindow()
    qtbot.addWidget(window)
    ids = {c.command_id for c in window.commands.all_commands()}
    assert {"view.dashboard", "view.validation", "view.duplicates", "view.rules"} <= ids
    # Running a navigation command switches the screen.
    window.commands.run("view.rules")
    assert window.stack.currentWidget() is not window.dashboard


def test_app_theme_manager_applies_stylesheet(qapp: ImportDoctorApp) -> None:
    # qapp is our ImportDoctorApp (see conftest qapp_cls); theme bootstrap ran at construction.
    assert qapp.theme_manager.resolved in (Theme.LIGHT, Theme.DARK, Theme.HIGH_CONTRAST)
    assert qapp.styleSheet()  # a stylesheet was applied


def test_theme_manager_switch_emits(qapp: ImportDoctorApp) -> None:
    manager = qapp.theme_manager
    received: list[str] = []
    manager.themeChanged.connect(received.append)
    resolved = manager.apply(Theme.DARK)
    assert resolved is Theme.DARK
    assert received and received[-1] == "dark"
    # Restore a neutral selection so later tests aren't affected by global app state.
    manager.apply(Theme.SYSTEM)


def test_file_menu_export_emits_signal(qtbot: QtBot) -> None:
    window = MainWindow()
    qtbot.addWidget(window)
    export_action = next(
        a for a in window.findChildren(QAction) if a.text() == "&Export cleaned data…"
    )
    with qtbot.waitSignal(window.exportRequested, timeout=1000):
        export_action.trigger()


def test_tools_menu_prepare_emits_signal(qtbot: QtBot) -> None:
    window = MainWindow()
    qtbot.addWidget(window)
    action = next(a for a in window.findChildren(QAction) if a.text() == "&Prepare for system…")
    with qtbot.waitSignal(window.prepareForSystemRequested, timeout=1000):
        action.trigger()


def test_tools_menu_normalize_headers_emits_signal(qtbot: QtBot) -> None:
    window = MainWindow()
    qtbot.addWidget(window)
    action = next(a for a in window.findChildren(QAction) if a.text() == "&Normalize headers")
    with qtbot.waitSignal(window.normalizeHeadersRequested, timeout=1000):
        action.trigger()


def test_file_menu_session_actions_emit_signals(qtbot: QtBot) -> None:
    window = MainWindow()
    qtbot.addWidget(window)
    save_action = next(a for a in window.findChildren(QAction) if a.text() == "&Save session…")
    open_action = next(a for a in window.findChildren(QAction) if a.text() == "Open &session…")
    with qtbot.waitSignal(window.saveSessionRequested, timeout=1000):
        save_action.trigger()
    with qtbot.waitSignal(window.openSessionRequested, timeout=1000):
        open_action.trigger()


def test_dropping_a_file_opens_it(qtbot: QtBot) -> None:
    """Dragging a file onto the window is the first gesture a desktop user tries."""
    from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl
    from PySide6.QtGui import QDropEvent

    window = MainWindow()
    qtbot.addWidget(window)
    seen: list[str] = []
    window.openPathRequested.connect(seen.append)

    # An absolute path in the running platform's own form: "C:/..." is not absolute on Linux,
    # where Qt turns it into "/C:/...".
    target = "C:/data/customers.csv" if sys.platform == "win32" else "/data/customers.csv"
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(target)])
    event = QDropEvent(
        QPointF(1, 1),
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )

    window.dropEvent(event)

    assert seen == [target]


def test_dropping_several_files_is_declined(qtbot: QtBot) -> None:
    """Opening only the first and ignoring the rest would look like data loss."""
    from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl
    from PySide6.QtGui import QDropEvent

    window = MainWindow()
    qtbot.addWidget(window)
    seen: list[str] = []
    window.openPathRequested.connect(seen.append)

    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile("a.csv"), QUrl.fromLocalFile("b.csv")])
    event = QDropEvent(
        QPointF(1, 1),
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )

    window.dropEvent(event)

    assert seen == []


def test_window_accepts_drops(qtbot: QtBot) -> None:
    window = MainWindow()
    qtbot.addWidget(window)
    assert window.acceptDrops() is True


def test_help_menu_offers_about_and_shortcuts(qtbot: QtBot) -> None:
    """There was no Help menu at all, so a user had nowhere to check the version."""
    window = MainWindow()
    qtbot.addWidget(window)

    from PySide6.QtWidgets import QMenu

    menus = {menu.title().replace("&", "") for menu in window.menuBar().findChildren(QMenu)}
    assert "Help" in menus

    labels = [action.text().replace("&", "") for action in window.findChildren(QAction)]
    assert "Keyboard shortcuts" in labels
    assert any(label.startswith("About") for label in labels)


def test_open_and_import_are_not_two_names_for_the_same_action(qtbot: QtBot) -> None:
    """The File menu previously had two differently-named items wired to one signal."""
    window = MainWindow()
    qtbot.addWidget(window)

    labels = [a.text().replace("&", "") for a in window.findChildren(QAction)]
    assert labels.count("Import data…") == 0


def test_application_has_an_icon(qapp: QApplication) -> None:
    """The built exe and the taskbar showed a generic placeholder before this."""
    assert not qapp.windowIcon().isNull()
    assert 16 in {size.width() for size in qapp.windowIcon().availableSizes()}


def test_application_reports_its_version(qapp: QApplication) -> None:
    from importdoctor import __version__

    assert qapp.applicationVersion() == __version__
