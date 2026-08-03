"""``MainWindow``: the top-level shell (menus, central view stack, status bar).

Hosts the screens in a ``QStackedWidget`` and owns the menu/status chrome. Module 21 lands the
shell + the dashboard; later modules add screens to the stack and wire their presenters. The
window holds no business logic — it routes user intent to presenters/services.
"""

from __future__ import annotations

from PySide6.QtGui import QAction
from PySide6.QtWidgets import QMainWindow, QStackedWidget, QWidget

from importdoctor.constants import APP_NAME
from importdoctor.ui.views.dashboard_view import DashboardView


class MainWindow(QMainWindow):
    """The application main window shell."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(APP_NAME)
        self.resize(1100, 720)

        self._stack = QStackedWidget(self)
        self.setCentralWidget(self._stack)

        self._dashboard = DashboardView(self)
        self._stack.addWidget(self._dashboard)

        self._build_menus()
        self.statusBar().showMessage("Ready")

    @property
    def dashboard(self) -> DashboardView:
        return self._dashboard

    @property
    def stack(self) -> QStackedWidget:
        return self._stack

    def show_dashboard(self) -> None:
        """Switch the central stack to the dashboard."""
        self._stack.setCurrentWidget(self._dashboard)

    def _build_menus(self) -> None:
        file_menu = self.menuBar().addMenu("&File")

        open_action = QAction("&Open…", self)
        open_action.setShortcut("Ctrl+O")
        open_action.triggered.connect(self._dashboard.openFileRequested)
        file_menu.addAction(open_action)

        import_action = QAction("&Import data…", self)
        import_action.triggered.connect(self._dashboard.importRequested)
        file_menu.addAction(import_action)

        file_menu.addSeparator()
        quit_action = QAction("&Quit", self)
        quit_action.setShortcut("Ctrl+Q")
        quit_action.triggered.connect(self.close)
        file_menu.addAction(quit_action)
