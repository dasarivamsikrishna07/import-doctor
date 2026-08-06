"""``ThemeManager``: applies rendered QSS to the app, follows the OS, and persists the choice.

The Qt runtime companion to the Qt-free tokens/QSS (Module 20): it resolves ``SYSTEM`` against
the OS color scheme, renders the stylesheet from :class:`ThemeTokens`, applies it to the
``QApplication``, emits :attr:`themeChanged`, and persists the selection via the ``Settings``
facade. See ``docs/05-ui-ux/02-design-system-and-theming.md``.
"""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication

from importdoctor.application.config.settings import Settings
from importdoctor.ui.themes.qss import build_stylesheet
from importdoctor.ui.themes.tokens import Theme, resolve_theme


class ThemeManager(QObject):
    """Applies and persists the active theme for a :class:`QApplication`."""

    themeChanged = Signal(str)  # resolved concrete theme value ("light"/"dark"/"high_contrast")

    def __init__(
        self,
        app: QApplication,
        settings: Settings | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._app = app
        self._settings = settings
        self._selected = Theme.SYSTEM
        self._resolved = Theme.LIGHT

    @property
    def selected(self) -> Theme:
        """The user's selection (may be ``SYSTEM``)."""
        return self._selected

    @property
    def resolved(self) -> Theme:
        """The concrete theme currently applied (``SYSTEM`` resolved to light/dark)."""
        return self._resolved

    def system_is_dark(self) -> bool:
        """True if the OS color scheme is dark (Qt 6.5+); False if unknown."""
        hints = QGuiApplication.styleHints()
        color_scheme = getattr(hints, "colorScheme", None)
        if color_scheme is None:  # pragma: no cover - only on very old Qt
            return False
        from PySide6.QtCore import Qt

        return bool(color_scheme() == Qt.ColorScheme.Dark)

    def apply(self, selected: Theme) -> Theme:
        """Resolve, render, and apply ``selected``; persist it; return the concrete theme."""
        self._selected = selected
        self._resolved = resolve_theme(selected, system_is_dark=self.system_is_dark())
        self._app.setStyleSheet(
            build_stylesheet(
                selected,
                system_is_dark=self.system_is_dark(),
                font_scale=self._font_scale(),
            )
        )
        if self._settings is not None:
            self._settings.theme = selected.value
        self.themeChanged.emit(self._resolved.value)
        return self._resolved

    def _font_scale(self) -> float:
        """The user's UI font scale, or 1.0 when there are no settings to read."""
        return 1.0 if self._settings is None else self._settings.font_scale

    def reapply(self) -> Theme:
        """Re-render the current theme, picking up a changed font scale."""
        return self.apply(self._selected)

    def apply_from_settings(self) -> Theme:
        """Apply the theme stored in settings (defaults to ``SYSTEM``)."""
        selected = Theme.SYSTEM
        if self._settings is not None:
            try:
                selected = Theme(self._settings.theme)
            except ValueError:
                selected = Theme.SYSTEM
        return self.apply(selected)
