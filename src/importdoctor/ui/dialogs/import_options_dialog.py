"""``ImportOptionsDialog``: choose encoding/delimiter/header before parsing (Module 22).

Collects a :class:`ParseOptions` for the import flow. "Auto" choices map to ``None`` so the parser
sniffs them. The dialog holds no parsing logic — it only builds options; the controller runs
:class:`ImportService` on a worker. See ``docs/05-ui-ux/03-screens-and-layouts.md``.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from importdoctor.domain.models.session import ParseOptions

# Display label -> delimiter char (None = auto/sniff).
_DELIMITERS: dict[str, str | None] = {
    "Auto-detect": None,
    "Comma ( , )": ",",
    "Semicolon ( ; )": ";",
    "Tab ( \\t )": "\t",
    "Pipe ( | )": "|",
}
_ENCODINGS: dict[str, str | None] = {
    "Auto-detect": None,
    "UTF-8": "utf-8",
    "UTF-8 with BOM": "utf-8-sig",
    "Latin-1": "latin-1",
    "Windows-1252": "cp1252",
}
# Tri-state header choice.
_HEADER: dict[str, bool | None] = {
    "Auto-detect": None,
    "First row is a header": True,
    "No header row": False,
}


class ImportOptionsDialog(QDialog):
    """Collects parse options for a source file."""

    def __init__(self, path: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Import options")
        self._path = path

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(f"File: {Path(path).name}", self))

        form = QFormLayout()
        self._encoding = QComboBox(self)
        self._encoding.setAccessibleName("Text encoding")
        self._encoding.setToolTip("How the characters in the file are stored")
        self._encoding.addItems(list(_ENCODINGS))
        self._delimiter = QComboBox(self)
        self._delimiter.setAccessibleName("Column separator")
        self._delimiter.setToolTip("The character that separates columns")
        self._delimiter.addItems(list(_DELIMITERS))
        self._header = QComboBox(self)
        self._header.setAccessibleName("First row is a header")
        self._header.setToolTip("Whether the first row holds column names")
        self._header.addItems(list(_HEADER))
        self._trim = QCheckBox("Trim surrounding whitespace on read", self)
        self._trim.setAccessibleName("Trim surrounding whitespace")
        self._trim.setToolTip("Remove spaces from the start and end of every value")
        form.addRow("Encoding", self._encoding)
        form.addRow("Delimiter", self._delimiter)
        form.addRow("Header", self._header)
        form.addRow("", self._trim)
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

    def parse_options(self) -> ParseOptions:
        """Build the :class:`ParseOptions` reflecting the current selections."""
        return ParseOptions(
            encoding=_ENCODINGS[self._encoding.currentText()],
            delimiter=_DELIMITERS[self._delimiter.currentText()],
            has_header=_HEADER[self._header.currentText()],
            trim_whitespace=self._trim.isChecked(),
        )
