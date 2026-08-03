"""Tests for the import, export, and preferences dialogs."""

from __future__ import annotations

from pathlib import Path

from importdoctor.application.config.settings import Settings
from importdoctor.domain.models.export import JsonShape
from importdoctor.infrastructure.persistence.config_store import FileConfigStore
from importdoctor.ui.dialogs.export_dialog import ExportDialog
from importdoctor.ui.dialogs.import_options_dialog import ImportOptionsDialog
from importdoctor.ui.dialogs.preferences_dialog import PreferencesDialog


def test_import_dialog_default_options(qtbot) -> None:
    dialog = ImportOptionsDialog("/data/people.csv")
    qtbot.addWidget(dialog)
    options = dialog.parse_options()
    assert options.encoding is None  # auto-detect
    assert options.delimiter is None
    assert options.has_header is None


def test_import_dialog_selected_options(qtbot) -> None:
    dialog = ImportOptionsDialog("/data/people.csv")
    qtbot.addWidget(dialog)
    dialog._encoding.setCurrentText("UTF-8")
    dialog._delimiter.setCurrentText("Semicolon ( ; )")
    dialog._header.setCurrentText("First row is a header")
    dialog._trim.setChecked(True)
    options = dialog.parse_options()
    assert options.encoding == "utf-8"
    assert options.delimiter == ";"
    assert options.has_header is True
    assert options.trim_whitespace is True


def test_export_dialog_builds_options(qtbot) -> None:
    dialog = ExportDialog("/out/clean.json")
    qtbot.addWidget(dialog)
    dialog._format.setCurrentText("json")
    dialog._json_shape.setCurrentText("JSON Lines")
    dialog._changelog.setChecked(True)
    options = dialog.export_options()
    assert options.format_id == "json"
    assert options.json_shape is JsonShape.LINES
    assert options.emit_change_log is True
    assert dialog.path == "/out/clean.json"


def test_preferences_dialog_reads_and_writes(qtbot, tmp_path: Path) -> None:
    store = FileConfigStore(tmp_path / "config.json")
    settings = Settings(store)
    dialog = PreferencesDialog(settings)
    qtbot.addWidget(dialog)
    # Defaults reflected.
    assert dialog._theme.currentText() == "system"
    # Edit and save.
    dialog._theme.setCurrentText("dark")
    dialog._validate_on_open.setChecked(False)
    dialog._log_level.setCurrentText("warning")
    dialog._save()
    assert settings.theme == "dark"
    assert settings.validate_on_open is False
    assert settings.log_level == "warning"
