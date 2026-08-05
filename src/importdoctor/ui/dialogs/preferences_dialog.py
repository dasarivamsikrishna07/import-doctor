"""``PreferencesDialog``: edit application settings via the :class:`Settings` facade (Module 29).

Reads current values on open and writes back on accept — always through the typed ``Settings``
facade (never raw config keys). No business logic. See ``docs/02-architecture/10-configuration.md``.
"""

from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QVBoxLayout,
    QWidget,
)

from importdoctor.application.config.defaults import FONT_SCALE_MAX, FONT_SCALE_MIN
from importdoctor.application.config.settings import Settings

_THEMES = ("system", "light", "dark", "high_contrast")
_LOG_LEVELS = ("debug", "info", "warning", "error")


class PreferencesDialog(QDialog):
    """A settings editor bound to the Settings facade."""

    def __init__(self, settings: Settings, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Preferences")
        self._settings = settings

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self._theme = QComboBox(self)
        self._theme.setAccessibleName("Colour theme")
        self._theme.setToolTip("Follow the system theme, or pick light or dark")
        self._theme.addItems(_THEMES)
        self._set_combo(self._theme, settings.theme)

        self._font_scale = QDoubleSpinBox(self)
        self._font_scale.setRange(FONT_SCALE_MIN, FONT_SCALE_MAX)
        self._font_scale.setSingleStep(0.1)
        self._font_scale.setValue(settings.font_scale)

        self._high_contrast = QCheckBox("High-contrast mode", self)
        self._high_contrast.setAccessibleName("High-contrast mode")
        self._high_contrast.setToolTip("Stronger colour contrast throughout the app")
        self._high_contrast.setChecked(settings.high_contrast)

        self._validate_on_open = QCheckBox("Validate automatically after opening a file", self)
        self._validate_on_open.setAccessibleName("Validate automatically after opening")
        self._validate_on_open.setToolTip("Run the checks as soon as a file is opened")
        self._validate_on_open.setChecked(settings.validate_on_open)

        self._log_level = QComboBox(self)
        self._log_level.setAccessibleName("Log detail level")
        self._log_level.setToolTip("How much detail to record in the local log file")
        self._log_level.addItems(_LOG_LEVELS)
        self._set_combo(self._log_level, settings.log_level)

        form.addRow("Theme", self._theme)
        form.addRow("Font scale", self._font_scale)
        form.addRow("", self._high_contrast)
        form.addRow("", self._validate_on_open)
        form.addRow("Log level", self._log_level)
        layout.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            parent=self,
        )
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    @staticmethod
    def _set_combo(combo: QComboBox, value: str) -> None:
        index = combo.findText(value)
        if index >= 0:
            combo.setCurrentIndex(index)

    def _save(self) -> None:
        """Persist the edited settings through the facade, then accept."""
        self._settings.theme = self._theme.currentText()
        self._settings.font_scale = self._font_scale.value()
        self._settings.set("ui/high_contrast", self._high_contrast.isChecked())
        self._settings.set("engine/validate_on_open", self._validate_on_open.isChecked())
        self._settings.set("logging/level", self._log_level.currentText())
        self.accept()
