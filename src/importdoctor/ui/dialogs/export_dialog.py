"""``ExportDialog``: choose destination format and options (Module 28).

Collects an :class:`ExportOptions`; the controller runs :class:`ExportService` on a worker. The
dialog holds no export logic. See ``docs/03-engine/10-export-engine.md``.
"""

from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QVBoxLayout,
    QWidget,
)

from importdoctor.domain.models.export import ExportOptions, JsonShape

_FORMATS = ("csv", "tsv", "xlsx", "json", "xml")
_DELIMITERS = {"Comma ( , )": ",", "Semicolon ( ; )": ";", "Tab ( \\t )": "\t", "Pipe ( | )": "|"}
_JSON_SHAPES = {
    "Records (array)": JsonShape.RECORDS,
    "JSON Lines": JsonShape.LINES,
    "Nested": JsonShape.NESTED,
}


class ExportDialog(QDialog):
    """Collects export options for a destination path."""

    def __init__(self, path: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Export")
        self._path = path

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self._format = QComboBox(self)
        self._format.addItems(_FORMATS)
        self._delimiter = QComboBox(self)
        self._delimiter.addItems(list(_DELIMITERS))
        self._json_shape = QComboBox(self)
        self._json_shape.addItems(list(_JSON_SHAPES))
        self._header = QCheckBox("Include header row", self)
        self._header.setChecked(True)
        self._changelog = QCheckBox("Also export the applied-fix change-log", self)
        self._overwrite = QCheckBox("Overwrite if the file exists", self)

        form.addRow("Format", self._format)
        form.addRow("CSV delimiter", self._delimiter)
        form.addRow("JSON shape", self._json_shape)
        form.addRow("", self._header)
        form.addRow("", self._changelog)
        form.addRow("", self._overwrite)
        layout.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            parent=self,
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    @property
    def path(self) -> str:
        return self._path

    def export_options(self) -> ExportOptions:
        """Build :class:`ExportOptions` from the current selections."""
        return ExportOptions(
            format_id=self._format.currentText(),
            delimiter=_DELIMITERS[self._delimiter.currentText()],
            json_shape=_JSON_SHAPES[self._json_shape.currentText()],
            include_header=self._header.isChecked(),
            emit_change_log=self._changelog.isChecked(),
            overwrite=self._overwrite.isChecked(),
        )
