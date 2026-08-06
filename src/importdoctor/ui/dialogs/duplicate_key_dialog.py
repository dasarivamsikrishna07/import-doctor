"""``DuplicateKeyDialog``: choose which columns decide that two rows are the same record.

Duplicate detection compared every column, which only ever finds byte-identical rows. Real
duplicates in a CRM or HR export differ somewhere — a system-assigned id, a second phone number,
a stale job title — so comparing everything reported "no duplicates" on files full of them.
:class:`DuplicateService` has always accepted ``key_columns``; this is the screen that asks for
them. Pure view: it collects a selection and returns it.
"""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

_PROMPT = "Two rows are the same record when these columns match:"
_HINT = (
    "Leave every column ticked to find only rows that are identical throughout. Untick the ones "
    "that vary between copies of the same record — an id, a timestamp, a note — to find the "
    "duplicates that matter. Capitalisation and surrounding spaces are ignored either way."
)


class DuplicateKeyDialog(QDialog):
    """Collects the key columns for a duplicate scan."""

    def __init__(self, columns: Sequence[str], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("DuplicateKeyPicker")
        self.setWindowTitle("Find duplicates")
        self.resize(460, 480)

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(_PROMPT, self))

        self._list = QListWidget(self)
        self._list.setAccessibleName("Columns that identify a duplicate")
        for name in columns:
            item = QListWidgetItem(name, self._list)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            # Every column ticked reproduces the previous behaviour, so opening this dialog and
            # pressing OK changes nothing for someone who wants exact-duplicate matching.
            item.setCheckState(Qt.CheckState.Checked)
        self._list.itemChanged.connect(self._refresh_ok)
        layout.addWidget(self._list, 1)

        hint = QLabel(_HINT, self)
        hint.setObjectName("AppSubtitle")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        selectors = QHBoxLayout()
        all_button = QPushButton("Select all", self)
        all_button.clicked.connect(lambda: self._set_all(Qt.CheckState.Checked))
        none_button = QPushButton("Select none", self)
        none_button.clicked.connect(lambda: self._set_all(Qt.CheckState.Unchecked))
        selectors.addWidget(all_button)
        selectors.addWidget(none_button)
        selectors.addStretch(1)
        layout.addLayout(selectors)

        self._buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self
        )
        self._buttons.accepted.connect(self.accept)
        self._buttons.rejected.connect(self.reject)
        layout.addWidget(self._buttons)

    def key_columns(self) -> tuple[str, ...]:
        """The ticked columns, in the dataset's own order."""
        return tuple(
            item.text() for item in self._items() if item.checkState() is Qt.CheckState.Checked
        )

    def set_key_columns(self, columns: Sequence[str]) -> None:
        """Tick exactly ``columns`` (used to restore a previous choice)."""
        wanted = set(columns)
        for item in self._items():
            state = Qt.CheckState.Checked if item.text() in wanted else Qt.CheckState.Unchecked
            item.setCheckState(state)

    def _items(self) -> list[QListWidgetItem]:
        return [item for item in (self._list.item(i) for i in range(self._list.count())) if item]

    def _set_all(self, state: Qt.CheckState) -> None:
        for item in self._items():
            item.setCheckState(state)

    def _refresh_ok(self) -> None:
        # Comparing on no columns would make every row a duplicate of every other.
        ok = self._buttons.button(QDialogButtonBox.StandardButton.Ok)
        ok.setEnabled(bool(self.key_columns()))
