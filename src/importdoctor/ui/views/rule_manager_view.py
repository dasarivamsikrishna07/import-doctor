"""``RuleManagerView``: browse installed rules and enable/disable them (Module 26).

Renders rule metadata (title, category, dimension, severity) with a search box and per-rule
toggle, emitting ``ruleToggled``. Enable/disable state is persisted elsewhere (a profile /
ConfigStore); this view only displays and signals.
"""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QLineEdit,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from importdoctor.domain.rules.base import RuleMetadata

_RULE_ID_ROLE = Qt.ItemDataRole.UserRole


class RuleManagerView(QWidget):
    """Lists rules with enable/disable checkboxes and search."""

    ruleToggled = Signal(str, bool)  # rule_id, enabled

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("RuleManager")
        layout = QVBoxLayout(self)

        self._search = QLineEdit(self)
        self._search.setPlaceholderText("Search rules…")
        self._search.textChanged.connect(self._apply_filter)
        layout.addWidget(self._search)

        self._tree = QTreeWidget(self)
        self._tree.setHeaderLabels(["Rule", "Category", "Dimension", "Severity"])
        self._tree.itemChanged.connect(self._on_item_changed)
        layout.addWidget(self._tree, 1)

    def set_rules(self, rules: Sequence[RuleMetadata], enabled_ids: set[str] | None = None) -> None:
        """Populate the rule list; ``enabled_ids`` (or ``default_enabled``) sets the checkboxes."""
        self._tree.blockSignals(True)
        self._tree.clear()
        for meta in rules:
            item = QTreeWidgetItem(
                self._tree,
                [
                    meta.title,
                    meta.category.value,
                    meta.dimension.value,
                    meta.default_severity.value,
                ],
            )
            item.setData(0, _RULE_ID_ROLE, meta.rule_id)
            item.setToolTip(0, meta.description)
            enabled = (
                meta.rule_id in enabled_ids if enabled_ids is not None else meta.default_enabled
            )
            item.setCheckState(0, Qt.CheckState.Checked if enabled else Qt.CheckState.Unchecked)
        self._tree.blockSignals(False)

    def _apply_filter(self, text: str) -> None:
        needle = text.strip().lower()
        for i in range(self._tree.topLevelItemCount()):
            item = self._tree.topLevelItem(i)
            if item is None:  # pragma: no cover - defensive; index is always in range here
                continue
            haystack = " ".join(item.text(c) for c in range(item.columnCount())).lower()
            item.setHidden(bool(needle) and needle not in haystack)

    def _on_item_changed(self, item: QTreeWidgetItem, column: int) -> None:
        if column != 0:
            return
        rule_id = item.data(0, _RULE_ID_ROLE)
        if isinstance(rule_id, str):
            self.ruleToggled.emit(rule_id, item.checkState(0) == Qt.CheckState.Checked)
