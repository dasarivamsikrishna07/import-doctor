"""``ImportDoctorApp``: the QApplication subclass and theme bootstrap.

Sets the org/app identity (used by native dialogs and any future QSettings), and applies the
theme via :class:`ThemeManager`. The composition root (Module 40) constructs this with the wired
services; today it can also stand alone for UI development/tests.
"""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtWidgets import QApplication

from importdoctor import __version__
from importdoctor.application.config.settings import Settings
from importdoctor.constants import APP_NAME, ORG_NAME
from importdoctor.ui.assets import app_icon
from importdoctor.ui.themes.theme_manager import ThemeManager


class ImportDoctorApp(QApplication):
    """The Import Doctor QApplication, with theme bootstrap."""

    def __init__(self, argv: Sequence[str] | None = None, settings: Settings | None = None) -> None:
        super().__init__(list(argv) if argv is not None else [])
        self.setApplicationName(APP_NAME)
        self.setOrganizationName(ORG_NAME)
        self.setApplicationVersion(__version__)
        icon = app_icon()
        if not icon.isNull():
            # Without this the taskbar, title bar and alt-tab all show a generic placeholder.
            self.setWindowIcon(icon)
        self._theme_manager = ThemeManager(self, settings)
        self._theme_manager.apply_from_settings()

    @property
    def theme_manager(self) -> ThemeManager:
        return self._theme_manager
