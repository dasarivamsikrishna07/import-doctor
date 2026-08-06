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

from importdoctor.domain.models.export import ExportOptions, FormulaSafety, JsonShape

_FORMATS = ("csv", "tsv", "xlsx", "json", "xml")
# Export neutralises cells a spreadsheet would run as a formula (10-export-engine.md §11). That
# also catches ordinary data -- "+1 (555) 123-4567" picks up a leading apostrophe -- so the
# choice belongs to the user rather than happening silently. Wording says what happens to the
# data, not what the mode is called.
_FORMULA_SAFETY = {
    "Protect against spreadsheet formulas (recommended)": FormulaSafety.PREFIX_QUOTE,
    "Keep values exactly as they are": FormulaSafety.NONE,
}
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
        self._format.setAccessibleName("Export format")
        self._format.setToolTip("The file type to write")
        self._format.addItems(_FORMATS)
        self._delimiter = QComboBox(self)
        self._delimiter.setAccessibleName("Column separator")
        self._delimiter.setToolTip("The character between columns in the exported file")
        self._delimiter.addItems(list(_DELIMITERS))
        self._json_shape = QComboBox(self)
        self._json_shape.setAccessibleName("JSON layout")
        self._json_shape.setToolTip("Whether to write one array or one record per line")
        self._json_shape.addItems(list(_JSON_SHAPES))
        self._header = QCheckBox("Include header row", self)
        self._header.setAccessibleName("Include header row")
        self._header.setToolTip("Write the column names as the first row")
        self._header.setChecked(True)
        self._changelog = QCheckBox("Also export the applied-fix change-log", self)
        self._changelog.setAccessibleName("Export the change log as well")
        self._changelog.setToolTip("Write a second file listing every change that was applied")
        # There is deliberately no "Overwrite if the file exists" box here. The save dialog that
        # chose this path already asked "replace it?" and got an answer; asking a second time,
        # in different words and defaulted to off, meant a user who had just clicked Replace
        # was told "Failed: <file> already exists." with no way forward. The controller carries
        # the consent the save dialog obtained.

        self._formula_safety = QComboBox(self)
        self._formula_safety.setAccessibleName("Spreadsheet safety")
        self._formula_safety.setToolTip(
            "A cell starting with =, +, - or @ is run as a formula when the file is opened in "
            "Excel. Protecting them adds a leading apostrophe so they stay text."
        )
        self._formula_safety.addItems(list(_FORMULA_SAFETY))

        form.addRow("Format", self._format)
        form.addRow("CSV delimiter", self._delimiter)
        form.addRow("JSON shape", self._json_shape)
        form.addRow("Spreadsheet safety", self._formula_safety)
        form.addRow("", self._header)
        form.addRow("", self._changelog)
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
            sanitize_formulas=_FORMULA_SAFETY[self._formula_safety.currentText()],
        )
