"""``MainWindow``: the top-level shell (menus, navigable view stack, status bar, palette).

Hosts the Phase 4 screens in a ``QStackedWidget`` with a View menu, a command registry driving a
Ctrl+Shift+P palette, a shortcut manager, and a notification surface. The window holds no business
logic — presenters/services are wired by the composition root (Module 40). Screens are created
here so the shell is navigable during development.
"""

from __future__ import annotations

from functools import partial

from PySide6.QtCore import QMimeData, Qt, Signal
from PySide6.QtGui import QAction, QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import QMainWindow, QStackedWidget, QWidget

from importdoctor.constants import APP_NAME
from importdoctor.ui.app.command_router import CommandRegistry
from importdoctor.ui.app.shortcuts import Command, ShortcutManager
from importdoctor.ui.views.dashboard_view import DashboardView
from importdoctor.ui.views.data_grid_view import DataGridView
from importdoctor.ui.views.diff_view import DiffView
from importdoctor.ui.views.duplicate_review_view import DuplicateReviewView
from importdoctor.ui.views.mapping_view import MappingView
from importdoctor.ui.views.quality_dashboard_view import QualityDashboardView
from importdoctor.ui.views.rule_manager_view import RuleManagerView
from importdoctor.ui.views.validation_view import ValidationView
from importdoctor.ui.workers.task_manager import TaskManager


class MainWindow(QMainWindow):
    """The application main window shell."""

    openRequested = Signal()  # user asked to open a file (controller shows the picker)
    openPathRequested = Signal(str)  # user activated a specific recent path
    reopenWithOptionsRequested = Signal()  # re-read the file with hand-picked parse settings
    exportRequested = Signal()  # user asked to export the (cleaned) data
    exportReportRequested = Signal()  # File -> Export report (controller generates it)
    saveSessionRequested = Signal()  # File -> Save session
    openSessionRequested = Signal()  # File -> Open session
    undoRequested = Signal()  # Edit -> Undo (controller reverts the last fix)
    redoRequested = Signal()  # Edit -> Redo (controller re-applies the last undone fix)
    findDuplicatesRequested = Signal()  # Tools -> Find duplicates (controller runs detection)
    prepareForSystemRequested = Signal()  # Tools -> Prepare for system (template picker)
    normalizeHeadersRequested = Signal()  # Tools -> Normalize headers
    showShortcutsRequested = Signal()  # Help -> Keyboard shortcuts (opens the command palette)
    preferencesRequested = Signal()  # Edit -> Preferences (theme, font scale, logging)
    licenseRequested = Signal()  # Help -> Licence (show entitlement, activate a key)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(APP_NAME)
        self.resize(1100, 720)

        self._tasks = TaskManager(self)
        self._commands = CommandRegistry(self)
        self._shortcuts = ShortcutManager(self)

        self._app_version = "unknown"
        self.setAcceptDrops(True)

        self._stack = QStackedWidget(self)
        self.setCentralWidget(self._stack)

        # The navigable screens (thin shells; presenters/controller wired at composition).
        self._dashboard = DashboardView(self)
        self._data_grid = DataGridView(self)
        self._validation = ValidationView(self)
        self._diff = DiffView(self)
        self._mapping = MappingView(self)
        self._quality = QualityDashboardView(self)
        self._duplicates = DuplicateReviewView(self)
        self._rules = RuleManagerView(self)
        self._screens: dict[str, QWidget] = {
            "dashboard": self._dashboard,
            "data": self._data_grid,
            "validation": self._validation,
            "quality": self._quality,
            "diff": self._diff,
            "mapping": self._mapping,
            "duplicates": self._duplicates,
            "rules": self._rules,
        }
        for widget in self._screens.values():
            self._stack.addWidget(widget)

        # Dashboard intent -> window-level open signals (the controller consumes them).
        self._dashboard.openFileRequested.connect(self.openRequested)
        self._dashboard.recentActivated.connect(self.openPathRequested)

        self._build_menus()
        self._register_commands()
        self.statusBar().showMessage("Ready")

    @property
    def data_grid(self) -> DataGridView:
        return self._data_grid

    @property
    def validation(self) -> ValidationView:
        return self._validation

    @property
    def diff_view(self) -> DiffView:
        return self._diff

    @property
    def duplicates_view(self) -> DuplicateReviewView:
        return self._duplicates

    @property
    def rules_view(self) -> RuleManagerView:
        return self._rules

    @property
    def mapping_view(self) -> MappingView:
        return self._mapping

    @property
    def quality_view(self) -> QualityDashboardView:
        return self._quality

    # --- accessors ---------------------------------------------------------------------------

    @property
    def dashboard(self) -> DashboardView:
        return self._dashboard

    @property
    def stack(self) -> QStackedWidget:
        return self._stack

    @property
    def commands(self) -> CommandRegistry:
        return self._commands

    @property
    def tasks(self) -> TaskManager:
        return self._tasks

    def show_screen(self, name: str) -> None:
        """Switch the central stack to the named screen."""
        widget = self._screens.get(name)
        if widget is not None:
            self._stack.setCurrentWidget(widget)

    def set_undo_redo_enabled(self, can_undo: bool, can_redo: bool) -> None:
        """Reflect the fix history's availability in the Edit menu."""
        self._undo_action.setEnabled(can_undo)
        self._redo_action.setEnabled(can_redo)

    def show_dashboard(self) -> None:
        """Switch to the dashboard."""
        self.show_screen("dashboard")

    def set_app_version(self, version: str) -> None:
        """Tell the shell which version to show in Help -> About."""
        self._app_version = version

    def show_about(self) -> None:
        """Open the About dialog."""
        from importdoctor.ui.dialogs.about_dialog import AboutDialog

        AboutDialog(self._app_version, self).exec()

    # --- drag and drop -----------------------------------------------------------------------

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        """Accept a dragged file so the obvious gesture works."""
        if _dropped_path(event.mimeData()) is not None:
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:
        """Open the dropped file."""
        path = _dropped_path(event.mimeData())
        if path is None:
            event.ignore()
            return
        event.acceptProposedAction()
        self.openPathRequested.emit(path)

    # --- setup -------------------------------------------------------------------------------

    def _build_menus(self) -> None:
        file_menu = self.menuBar().addMenu("&File")
        open_action = QAction("&Open…", self)
        open_action.setShortcut("Ctrl+O")
        open_action.triggered.connect(self.openRequested)
        file_menu.addAction(open_action)
        # "Import data..." used to be a second entry wired to the very same signal as Open,
        # which gave the menu two differently-named items that did exactly the same thing.
        # Opening auto-detects encoding/delimiter/header. This is the escape hatch for the
        # times detection gets it wrong -- an option, not a toll booth in front of every open.
        reopen_action = QAction("Reopen with import &options…", self)
        reopen_action.setStatusTip(
            "Re-read this file with encoding, delimiter and header set by hand"
        )
        reopen_action.triggered.connect(self.reopenWithOptionsRequested)
        file_menu.addAction(reopen_action)
        file_menu.addSeparator()
        open_session_action = QAction("Open &session…", self)
        open_session_action.setShortcut("Ctrl+Shift+O")
        open_session_action.triggered.connect(self.openSessionRequested)
        file_menu.addAction(open_session_action)
        save_session_action = QAction("&Save session…", self)
        save_session_action.setShortcut("Ctrl+S")
        save_session_action.triggered.connect(self.saveSessionRequested)
        file_menu.addAction(save_session_action)
        file_menu.addSeparator()
        export_action = QAction("&Export cleaned data…", self)
        export_action.setShortcut("Ctrl+E")
        export_action.triggered.connect(self.exportRequested)
        file_menu.addAction(export_action)
        report_action = QAction("Export &report…", self)
        report_action.setShortcut("Ctrl+R")
        report_action.triggered.connect(self.exportReportRequested)
        file_menu.addAction(report_action)
        file_menu.addSeparator()
        quit_action = QAction("&Quit", self)
        quit_action.setShortcut("Ctrl+Q")
        quit_action.triggered.connect(self.close)
        file_menu.addAction(quit_action)

        edit_menu = self.menuBar().addMenu("&Edit")
        self._undo_action = QAction("&Undo", self)
        self._undo_action.setShortcut("Ctrl+Z")
        self._undo_action.setEnabled(False)
        self._undo_action.triggered.connect(self.undoRequested)
        edit_menu.addAction(self._undo_action)
        self._redo_action = QAction("&Redo", self)
        self._redo_action.setShortcut("Ctrl+Y")
        self._redo_action.setEnabled(False)
        self._redo_action.triggered.connect(self.redoRequested)
        edit_menu.addAction(self._redo_action)
        edit_menu.addSeparator()
        # The Preferences dialog existed but nothing opened it, so the theme, font scale and
        # log level it edits were unreachable however carefully they were implemented.
        preferences_action = QAction("&Preferences…", self)
        preferences_action.setShortcut("Ctrl+,")
        preferences_action.setStatusTip("Theme, text size, and logging")
        preferences_action.triggered.connect(self.preferencesRequested)
        edit_menu.addAction(preferences_action)

        tools_menu = self.menuBar().addMenu("&Tools")
        prepare_action = QAction("&Prepare for system…", self)
        prepare_action.setShortcut("Ctrl+Shift+T")
        prepare_action.triggered.connect(self.prepareForSystemRequested)
        tools_menu.addAction(prepare_action)
        dedup_action = QAction("Find &duplicates…", self)  # ellipsis: it asks before scanning
        dedup_action.setShortcut("Ctrl+D")
        dedup_action.setStatusTip("Choose which columns identify a duplicate, then scan")
        dedup_action.triggered.connect(self.findDuplicatesRequested)
        tools_menu.addAction(dedup_action)
        headers_action = QAction("&Normalize headers", self)
        headers_action.triggered.connect(self.normalizeHeadersRequested)
        tools_menu.addAction(headers_action)

        view_menu = self.menuBar().addMenu("&View")
        for name, label in (
            ("dashboard", "&Dashboard"),
            ("data", "&Data"),
            ("validation", "&Validation"),
            ("quality", "&Quality"),
            ("diff", "Di&ff"),
            ("duplicates", "D&uplicates"),
            ("rules", "&Rules"),
        ):
            action = QAction(label, self)
            action.triggered.connect(lambda _=False, n=name: self.show_screen(n))
            view_menu.addAction(action)

        # Help goes last: every desktop convention puts it at the right-hand end of the bar,
        # and a user looking for About scans there first.
        help_menu = self.menuBar().addMenu("&Help")
        shortcuts_action = QAction("&Keyboard shortcuts", self)
        shortcuts_action.setShortcut("Ctrl+/")
        shortcuts_action.triggered.connect(self.showShortcutsRequested)
        help_menu.addAction(shortcuts_action)
        help_menu.addSeparator()
        license_action = QAction("&Licence…", self)
        license_action.setStatusTip("See your edition and activate a licence key")
        license_action.triggered.connect(self.licenseRequested)
        help_menu.addAction(license_action)
        help_menu.addSeparator()
        about_action = QAction(f"&About {APP_NAME}", self)
        about_action.triggered.connect(self.show_about)
        help_menu.addAction(about_action)

    def _register_commands(self) -> None:
        for name, label in (
            ("dashboard", "Go to Dashboard"),
            ("validation", "Go to Validation"),
            ("quality", "Go to Quality"),
            ("diff", "Go to Diff"),
            ("duplicates", "Go to Duplicates"),
            ("rules", "Go to Rules"),
        ):
            self._commands.register(
                Command(f"view.{name}", label, "", partial(self.show_screen, name))
            )
        self._commands.register(
            Command("tools.dedup", "Find duplicates", "Ctrl+D", self.findDuplicatesRequested.emit)
        )
        self._commands.register(
            Command(
                "tools.prepare",
                "Prepare for system",
                "Ctrl+Shift+T",
                self.prepareForSystemRequested.emit,
            )
        )
        self._commands.register(
            Command("file.report", "Export report", "Ctrl+R", self.exportReportRequested.emit)
        )
        self._commands.register(
            Command("file.save_session", "Save session", "Ctrl+S", self.saveSessionRequested.emit)
        )
        self._commands.register(
            Command(
                "file.open_session",
                "Open session",
                "Ctrl+Shift+O",
                self.openSessionRequested.emit,
            )
        )
        self._shortcuts.register(
            Command("palette.open", "Command Palette", "Ctrl+Shift+P", self._open_palette)
        )

    def _open_palette(self) -> None:
        from importdoctor.ui.views.command_palette import CommandPalette

        palette = CommandPalette(self._commands, self)
        palette.setWindowFlags(Qt.WindowType.Popup)
        palette.commandChosen.connect(palette.close)
        palette.show()

    def closeEvent(self, event: object) -> None:
        """Stop background tasks cleanly on close."""
        self._tasks.shutdown()
        super().closeEvent(event)  # type: ignore[arg-type]


def _dropped_path(mime: QMimeData) -> str | None:
    """The single local file being dropped, or ``None`` if this is not one.

    Multi-file drops are declined rather than silently opening only the first: the app works on
    one source at a time, and quietly ignoring the rest would look like data loss.
    """
    if not mime.hasUrls():
        return None
    urls = [url for url in mime.urls() if url.isLocalFile()]
    if len(urls) != 1:
        return None
    return urls[0].toLocalFile()
