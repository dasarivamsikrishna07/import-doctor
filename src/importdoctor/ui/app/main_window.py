"""``MainWindow``: the top-level shell (menus, navigable view stack, status bar, palette).

Hosts the Phase 4 screens in a ``QStackedWidget`` with a View menu, a command registry driving a
Ctrl+Shift+P palette, a shortcut manager, and a notification surface. The window holds no business
logic — presenters/services are wired by the composition root (Module 40). Screens are created
here so the shell is navigable during development.
"""

from __future__ import annotations

from functools import partial

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QMainWindow, QStackedWidget, QWidget

from importdoctor.constants import APP_NAME
from importdoctor.ui.app.command_router import CommandRegistry
from importdoctor.ui.app.shortcuts import Command, ShortcutManager
from importdoctor.ui.views.dashboard_view import DashboardView
from importdoctor.ui.views.data_grid_view import DataGridView
from importdoctor.ui.views.duplicate_review_view import DuplicateReviewView
from importdoctor.ui.views.rule_manager_view import RuleManagerView
from importdoctor.ui.views.validation_view import ValidationView
from importdoctor.ui.workers.task_manager import TaskManager


class MainWindow(QMainWindow):
    """The application main window shell."""

    openRequested = Signal()  # user asked to open a file (controller shows the picker)
    openPathRequested = Signal(str)  # user activated a specific recent path
    exportRequested = Signal()  # user asked to export the (cleaned) data

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(APP_NAME)
        self.resize(1100, 720)

        self._tasks = TaskManager(self)
        self._commands = CommandRegistry(self)
        self._shortcuts = ShortcutManager(self)

        self._stack = QStackedWidget(self)
        self.setCentralWidget(self._stack)

        # The navigable screens (thin shells; presenters/controller wired at composition).
        self._dashboard = DashboardView(self)
        self._data_grid = DataGridView(self)
        self._validation = ValidationView(self)
        self._duplicates = DuplicateReviewView(self)
        self._rules = RuleManagerView(self)
        self._screens: dict[str, QWidget] = {
            "dashboard": self._dashboard,
            "data": self._data_grid,
            "validation": self._validation,
            "duplicates": self._duplicates,
            "rules": self._rules,
        }
        for widget in self._screens.values():
            self._stack.addWidget(widget)

        # Dashboard intent -> window-level open signals (the controller consumes them).
        self._dashboard.openFileRequested.connect(self.openRequested)
        self._dashboard.importRequested.connect(self.openRequested)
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

    def show_dashboard(self) -> None:
        """Switch to the dashboard."""
        self.show_screen("dashboard")

    # --- setup -------------------------------------------------------------------------------

    def _build_menus(self) -> None:
        file_menu = self.menuBar().addMenu("&File")
        open_action = QAction("&Open…", self)
        open_action.setShortcut("Ctrl+O")
        open_action.triggered.connect(self.openRequested)
        file_menu.addAction(open_action)
        import_action = QAction("&Import data…", self)
        import_action.triggered.connect(self.openRequested)
        file_menu.addAction(import_action)
        file_menu.addSeparator()
        export_action = QAction("&Export cleaned data…", self)
        export_action.setShortcut("Ctrl+E")
        export_action.triggered.connect(self.exportRequested)
        file_menu.addAction(export_action)
        file_menu.addSeparator()
        quit_action = QAction("&Quit", self)
        quit_action.setShortcut("Ctrl+Q")
        quit_action.triggered.connect(self.close)
        file_menu.addAction(quit_action)

        view_menu = self.menuBar().addMenu("&View")
        for name, label in (
            ("dashboard", "&Dashboard"),
            ("data", "&Data"),
            ("validation", "&Validation"),
            ("duplicates", "D&uplicates"),
            ("rules", "&Rules"),
        ):
            action = QAction(label, self)
            action.triggered.connect(lambda _=False, n=name: self.show_screen(n))
            view_menu.addAction(action)

    def _register_commands(self) -> None:
        for name, label in (
            ("dashboard", "Go to Dashboard"),
            ("validation", "Go to Validation"),
            ("duplicates", "Go to Duplicates"),
            ("rules", "Go to Rules"),
        ):
            self._commands.register(
                Command(f"view.{name}", label, "", partial(self.show_screen, name))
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
