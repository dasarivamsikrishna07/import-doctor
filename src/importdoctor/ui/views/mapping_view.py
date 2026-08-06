"""``MappingView``: edit how source columns map to a target-system template's fields (Task 2).

One row per target field with a source-column dropdown and a live status
(✓ mapped / ⚠ missing required / ⚠ duplicate source / —), a list of unused source columns, a
readiness line, and Auto-map / Clear all / Apply actions. Pure view: it edits a
:class:`HeaderMapping` in place and signals intent; the controller re-validates and (at export)
applies the mapping. It never touches the dataset.
"""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import Signal
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from importdoctor.domain.models.schema import HeaderMapping
from importdoctor.domain.models.template import Template

_NONE_LABEL = "— none —"
_OK = QColor(30, 130, 60)
_ERROR = QColor(180, 40, 40)
_WARN = QColor(180, 110, 20)
_MUTED = QColor(120, 120, 120)


class MappingView(QWidget):
    """Editable column-mapping table for a chosen template."""

    mappingEdited = Signal()  # a dropdown changed
    autoMapRequested = Signal()
    clearRequested = Signal()
    applyRequested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("MappingScreen")
        self._template: Template | None = None
        self._source_columns: list[str] = []
        self._combos: dict[str, QComboBox] = {}
        self._required: dict[str, bool] = {}

        layout = QVBoxLayout(self)
        self._heading = QLabel("Column mapping", self)
        self._heading.setWordWrap(True)
        layout.addWidget(self._heading)
        self._readiness = QLabel("", self)
        self._readiness.setObjectName("MappingReadiness")
        self._readiness.setWordWrap(True)
        layout.addWidget(self._readiness)

        self._table = QTableWidget(0, 3, self)
        self._table.setHorizontalHeaderLabels(["Target field", "Source column", "Status"])
        self._table.setAccessibleName("Column mapping")
        self._table.verticalHeader().setVisible(False)
        self._table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self._table, 1)

        self._unused = QLabel("", self)
        self._unused.setObjectName("UnusedSources")
        self._unused.setWordWrap(True)
        layout.addWidget(self._unused)

        actions = QHBoxLayout()
        self._auto = QPushButton("Auto-map", self)
        self._clear = QPushButton("Clear all", self)
        # "&&" renders one literal ampersand. A single "&" is a mnemonic marker, so the button
        # read "Apply  validate" with the character silently eaten and a stray double space.
        self._apply = QPushButton("Apply && validate", self)
        self._auto.clicked.connect(self.autoMapRequested)
        self._clear.clicked.connect(self.clearRequested)
        self._apply.clicked.connect(self.applyRequested)
        actions.addWidget(self._auto)
        actions.addWidget(self._clear)
        actions.addStretch(1)
        actions.addWidget(self._apply)
        layout.addLayout(actions)

    # --- population --------------------------------------------------------------------------

    def set_context(
        self, template: Template, source_columns: Sequence[str], mapping: HeaderMapping
    ) -> None:
        """Rebuild the table for ``template`` with current ``mapping`` (no signals emitted)."""
        self._template = template
        self._source_columns = list(source_columns)
        self._combos.clear()
        self._required.clear()
        self._heading.setText(f"Map your columns to <b>{template.display_name}</b>")

        columns = template.schema.columns
        self._table.setRowCount(len(columns))
        for row, column in enumerate(columns):
            self._required[column.name] = column.required
            label = f"{column.name} *" if column.required else column.name
            name_item = QTableWidgetItem(label)
            name_item.setToolTip(column.description or "")
            self._table.setItem(row, 0, name_item)

            combo = QComboBox(self)
            combo.addItem(_NONE_LABEL, None)
            for source in self._source_columns:
                combo.addItem(source, source)
            current = mapping.incoming_for(column.name)
            index = combo.findData(current) if current is not None else 0
            combo.setCurrentIndex(index if index >= 0 else 0)
            combo.currentIndexChanged.connect(self._on_combo_changed)
            self._combos[column.name] = combo
            self._table.setCellWidget(row, 1, combo)

            self._table.setItem(row, 2, QTableWidgetItem(""))
        self._refresh_status()

    # --- read / test helpers -----------------------------------------------------------------

    def current_mapping(self) -> HeaderMapping:
        """Build a :class:`HeaderMapping` from the current dropdown selections."""
        schema_id = self._template.schema.schema_id if self._template is not None else ""
        pairs: list[tuple[str, str]] = []
        for target, combo in self._combos.items():
            source = combo.currentData()
            if source is not None:
                pairs.append((source, target))
        mapped_sources = {source for source, _ in pairs}
        unmapped_incoming = tuple(s for s in self._source_columns if s not in mapped_sources)
        unmapped_schema = tuple(t for t, c in self._combos.items() if c.currentData() is None)
        return HeaderMapping(
            schema_id=schema_id,
            pairs=tuple(pairs),
            unmapped_incoming=unmapped_incoming,
            unmapped_schema=unmapped_schema,
        )

    def set_readiness(self, text: str) -> None:
        self._readiness.setText(text)

    def set_source(self, target: str, source: str | None) -> None:
        """Programmatically set the source for a target (used by tests); emits ``mappingEdited``."""
        combo = self._combos[target]
        index = combo.findData(source) if source is not None else 0
        combo.setCurrentIndex(index if index >= 0 else 0)

    def status_text(self, target: str) -> str:
        row = list(self._combos).index(target)
        item = self._table.item(row, 2)
        return item.text() if item is not None else ""

    # --- internal ----------------------------------------------------------------------------

    def _on_combo_changed(self, _index: int) -> None:
        self._refresh_status()
        self.mappingEdited.emit()

    def _refresh_status(self) -> None:
        usage: dict[str, int] = {}
        for combo in self._combos.values():
            source = combo.currentData()
            if source is not None:
                usage[source] = usage.get(source, 0) + 1

        for row, (target, combo) in enumerate(self._combos.items()):
            source = combo.currentData()
            item = self._table.item(row, 2)
            if item is None:  # pragma: no cover - always set in set_context
                continue
            if source is None:
                if self._required[target]:
                    _set_status(item, "⚠ Missing required", _ERROR)
                else:
                    _set_status(item, "—", _MUTED)
            elif usage[source] > 1:
                _set_status(item, f"⚠ Duplicate: '{source}' used {usage[source]} times", _WARN)
            else:
                _set_status(item, "✓ Mapped", _OK)

        used = set(usage)
        unused = [s for s in self._source_columns if s not in used]
        self._unused.setText(
            f"Unused source columns ({len(unused)}): {', '.join(unused)}"
            if unused
            else "Unused source columns: none"
        )


def _set_status(item: QTableWidgetItem, text: str, color: QColor) -> None:
    item.setText(text)
    item.setForeground(QBrush(color))
