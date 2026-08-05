"""``CommandPalette``: Ctrl+Shift+P fuzzy command launcher (Module 31).

A searchable overlay over the :class:`CommandRegistry`: type to filter by label, Enter/activate to
run. Emits ``commandChosen`` and dispatches through the registry. See
``docs/05-ui-ux/07-command-palette.md``.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
    QWidget,
)

from importdoctor.ui.app.command_router import CommandRegistry

_COMMAND_ID_ROLE = Qt.ItemDataRole.UserRole


class CommandPalette(QWidget):
    """A filterable list of commands sourced from a :class:`CommandRegistry`."""

    commandChosen = Signal(str)  # command id

    def __init__(self, registry: CommandRegistry, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("CommandPalette")
        self._registry = registry

        layout = QVBoxLayout(self)
        self._search = QLineEdit(self)
        self._search.setAccessibleName("Command search")
        self._search.setPlaceholderText("Type a command…")
        self._search.textChanged.connect(self._refresh)
        layout.addWidget(self._search)

        self._list = QListWidget(self)
        self._list.setAccessibleName("Matching commands")
        self._list.itemActivated.connect(self._choose)
        layout.addWidget(self._list, 1)

        self._refresh("")

    def refresh(self) -> None:
        """Re-read commands from the registry with the current filter."""
        self._refresh(self._search.text())

    def _refresh(self, text: str) -> None:
        needle = text.strip().lower()
        self._list.clear()
        for command in self._registry.all_commands():
            if needle and needle not in command.label.lower():
                continue
            item = QListWidgetItem(command.label, self._list)
            item.setData(_COMMAND_ID_ROLE, command.command_id)

    def visible_count(self) -> int:
        """Number of commands currently shown."""
        return self._list.count()

    def _choose(self, item: QListWidgetItem) -> None:
        command_id = item.data(_COMMAND_ID_ROLE)
        if isinstance(command_id, str):
            self.commandChosen.emit(command_id)
            self._registry.run(command_id)
