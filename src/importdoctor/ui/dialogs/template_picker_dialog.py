"""``TemplatePickerDialog``: choose a target system to prepare a file for (Task 1).

A searchable, category-grouped list of target-system templates ("What are you importing into?").
Pure view: it is handed the templates and returns the chosen ``template_id``; the controller runs
the preparation. Scales to unlimited templates — categories are derived from the data.
"""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from importdoctor.domain.models.template import Template

_TEMPLATE_ID_ROLE = Qt.ItemDataRole.UserRole


class TemplatePickerDialog(QDialog):
    """Modal picker returning the selected ``template_id`` via :meth:`selected_template_id`."""

    def __init__(self, templates: Sequence[Template], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("TemplatePicker")
        self.setWindowTitle("Prepare for a system")
        self.resize(720, 480)
        self._selected: str | None = None

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("What are you importing into?", self))

        self._search = QLineEdit(self)
        self._search.setPlaceholderText("Search systems…")
        self._search.setAccessibleName("Search templates")
        self._search.textChanged.connect(self._apply_filter)
        layout.addWidget(self._search)

        self._tree = QTreeWidget(self)
        self._tree.setHeaderLabels(["System", "Details"])
        self._tree.setAccessibleName("Templates")
        # Column 0 kept Qt's default width, so every system name in a picker of systems was
        # elided to a bare "…" -- QuickBooks, HubSpot, Salesforce, Workday and Shopify were
        # indistinguishable, and the category headings read "Accounti…" and "eComme…".
        header = self._tree.header()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setStretchLastSection(True)
        self._tree.itemDoubleClicked.connect(self._on_double_click)
        self._tree.currentItemChanged.connect(self._on_current_changed)
        layout.addWidget(self._tree, 1)

        self._buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self
        )
        self._buttons.accepted.connect(self.accept)
        self._buttons.rejected.connect(self.reject)
        self._ok_button().setEnabled(False)
        layout.addWidget(self._buttons)

        self._populate(templates)

    # --- public API --------------------------------------------------------------------------

    def selected_template_id(self) -> str | None:
        """The chosen template id, or ``None`` if the dialog was cancelled/none selected."""
        return self._selected

    # --- internal ----------------------------------------------------------------------------

    def _ok_button(self) -> QPushButton:
        return self._buttons.button(QDialogButtonBox.StandardButton.Ok)

    def _populate(self, templates: Sequence[Template]) -> None:
        grouped: dict[str, list[Template]] = {}
        for template in templates:
            grouped.setdefault(template.category, []).append(template)
        for category in sorted(grouped):
            parent = QTreeWidgetItem(self._tree, [category, ""])
            parent.setFlags(parent.flags() & ~Qt.ItemFlag.ItemIsSelectable)
            for template in grouped[category]:
                child = QTreeWidgetItem(
                    parent,
                    [f"{template.icon} {template.display_name}".strip(), template.description],
                )
                child.setData(0, _TEMPLATE_ID_ROLE, template.template_id)
                child.setToolTip(
                    0,
                    f"{template.metadata.vendor} · {template.metadata.supported_product_version}",
                )
            parent.setExpanded(True)

    def _apply_filter(self, text: str) -> None:
        needle = text.strip().lower()
        for i in range(self._tree.topLevelItemCount()):
            group = self._tree.topLevelItem(i)
            if group is None:  # pragma: no cover - index always valid
                continue
            any_visible = False
            for j in range(group.childCount()):
                child = group.child(j)
                haystack = f"{child.text(0)} {child.text(1)}".lower()
                hidden = bool(needle) and needle not in haystack
                child.setHidden(hidden)
                any_visible = any_visible or not hidden
            group.setHidden(not any_visible)

    def _template_id_of(self, item: QTreeWidgetItem | None) -> str | None:
        if item is None:
            return None
        value = item.data(0, _TEMPLATE_ID_ROLE)
        return value if isinstance(value, str) else None

    def _on_current_changed(
        self, current: QTreeWidgetItem | None, _previous: QTreeWidgetItem | None
    ) -> None:
        self._selected = self._template_id_of(current)
        self._ok_button().setEnabled(self._selected is not None)

    def _on_double_click(self, item: QTreeWidgetItem, _column: int) -> None:
        if self._template_id_of(item) is not None:
            self._selected = self._template_id_of(item)
            self.accept()
