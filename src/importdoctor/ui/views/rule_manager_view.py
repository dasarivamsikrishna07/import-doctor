"""``RuleManagerView``: browse, enable/disable, and configure validation rules (Module 26).

A real management screen: a searchable rule list with enable toggles on the left, a metadata +
parameter editor on the right, and Save / Cancel / Reset Defaults / Revalidate actions with a busy
indicator. The view owns only a *working copy* of the settings (so Cancel discards); the controller
persists via :class:`RuleConfigService` and re-runs validation. No business logic here.
"""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from importdoctor.application.services.rule_config_service import RuleParamView, RuleView

_RULE_ID_ROLE = Qt.ItemDataRole.UserRole
_INT_BOUND = 1_000_000_000


class RuleManagerView(QWidget):
    """Lists rules with enable/disable + parameter editing, search, and save/reset/revalidate."""

    saveRequested = Signal()
    cancelRequested = Signal()
    resetRequested = Signal()
    revalidateRequested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("RuleManager")
        self._views: dict[str, RuleView] = {}
        self._enabled: dict[str, bool] = {}
        self._params: dict[str, dict[str, object]] = {}
        self._current_rule_id: str | None = None

        layout = QVBoxLayout(self)

        self._search = QLineEdit(self)
        self._search.setPlaceholderText("Search rules…")
        self._search.setAccessibleName("Search rules")
        self._search.textChanged.connect(self._apply_filter)
        layout.addWidget(self._search)

        body = QHBoxLayout()
        self._tree = QTreeWidget(self)
        self._tree.setHeaderLabels(["Rule", "Scope", "Dimension", "Severity"])
        self._tree.setAccessibleName("Rules")
        self._tree.itemChanged.connect(self._on_item_changed)
        self._tree.currentItemChanged.connect(self._on_selection_changed)
        body.addWidget(self._tree, 2)

        self._details = QWidget(self)
        self._details_layout = QVBoxLayout(self._details)
        self._title = QLabel("Select a rule", self._details)
        self._title.setWordWrap(True)
        self._meta = QLabel("", self._details)
        self._meta.setWordWrap(True)
        self._description = QLabel("", self._details)
        self._description.setWordWrap(True)
        self._details_layout.addWidget(self._title)
        self._details_layout.addWidget(self._meta)
        self._details_layout.addWidget(self._description)
        self._form_host = QWidget(self._details)
        self._form = QFormLayout(self._form_host)
        self._details_layout.addWidget(self._form_host)
        self._details_layout.addStretch(1)
        body.addWidget(self._details, 3)
        layout.addLayout(body, 1)

        self._progress = QProgressBar(self)
        self._progress.setVisible(False)
        layout.addWidget(self._progress)

        actions = QHBoxLayout()
        self._reset = QPushButton("Reset Defaults", self)
        self._revalidate = QPushButton("Revalidate", self)
        self._cancel = QPushButton("Cancel", self)
        self._save = QPushButton("Save", self)
        self._reset.clicked.connect(self.resetRequested)
        self._revalidate.clicked.connect(self.revalidateRequested)
        self._cancel.clicked.connect(self.cancelRequested)
        self._save.clicked.connect(self.saveRequested)
        actions.addWidget(self._reset)
        actions.addStretch(1)
        actions.addWidget(self._revalidate)
        actions.addWidget(self._cancel)
        actions.addWidget(self._save)
        layout.addLayout(actions)

    # --- population --------------------------------------------------------------------------

    def set_rules(self, rules: Sequence[RuleView]) -> None:
        """Populate the list and reset the working copy from persisted state."""
        self._views = {view.rule_id: view for view in rules}
        self._enabled = {view.rule_id: view.enabled for view in rules}
        self._params = {
            view.rule_id: {param.name: param.value for param in view.params} for view in rules
        }
        self._tree.blockSignals(True)
        self._tree.clear()
        for view in rules:
            item = QTreeWidgetItem(
                self._tree, [view.title, view.scope, view.dimension, view.severity]
            )
            item.setData(0, _RULE_ID_ROLE, view.rule_id)
            tooltip = view.description
            if not view.enabled_by_default:
                # Say why it is off rather than leaving the user to wonder: these rules need
                # configuration or are too noisy to run unasked, and they stay off until ticked.
                tooltip = f"{tooltip}\n\nOff by default — turn it on to include it."
                item.setText(0, f"{view.title}  (optional)")
            item.setToolTip(0, tooltip)
            state = Qt.CheckState.Checked if view.enabled else Qt.CheckState.Unchecked
            item.setCheckState(0, state)
        self._tree.blockSignals(False)
        self._clear_details()

    # --- working-copy accessors (used by the controller on Save) -----------------------------

    def enabled_ids(self) -> set[str]:
        """Rule ids currently ticked in the working copy.

        The ticked set is what gets saved: the service derives both "turned off" and "turned
        on" from it, so an opt-in rule can be switched on as well as off.
        """
        return {rule_id for rule_id, enabled in self._enabled.items() if enabled}

    def params(self) -> dict[str, dict[str, object]]:
        """The working-copy parameter values, per rule."""
        return {rule_id: dict(values) for rule_id, values in self._params.items()}

    def set_busy(self, busy: bool) -> None:
        """Show/hide an indeterminate progress bar while revalidation runs."""
        self._progress.setRange(0, 0 if busy else 1)
        self._progress.setVisible(busy)

    # --- test / programmatic helpers ---------------------------------------------------------

    def set_rule_enabled(self, rule_id: str, enabled: bool) -> None:
        """Toggle a rule's enabled state in the working copy (updates the checkbox)."""
        for i in range(self._tree.topLevelItemCount()):
            item = self._tree.topLevelItem(i)
            if item is not None and item.data(0, _RULE_ID_ROLE) == rule_id:
                item.setCheckState(0, Qt.CheckState.Checked if enabled else Qt.CheckState.Unchecked)
                return

    def set_param_value(self, rule_id: str, name: str, value: object) -> None:
        """Set a parameter value directly in the working copy."""
        self._params.setdefault(rule_id, {})[name] = value

    # --- internal ----------------------------------------------------------------------------

    def _apply_filter(self, text: str) -> None:
        needle = text.strip().lower()
        for i in range(self._tree.topLevelItemCount()):
            item = self._tree.topLevelItem(i)
            if item is None:  # pragma: no cover - index always valid here
                continue
            haystack = " ".join(item.text(c) for c in range(item.columnCount())).lower()
            item.setHidden(bool(needle) and needle not in haystack)

    def _on_item_changed(self, item: QTreeWidgetItem, column: int) -> None:
        if column != 0:
            return
        rule_id = item.data(0, _RULE_ID_ROLE)
        if isinstance(rule_id, str):
            self._enabled[rule_id] = item.checkState(0) == Qt.CheckState.Checked

    def _on_selection_changed(
        self, current: QTreeWidgetItem | None, _previous: QTreeWidgetItem | None
    ) -> None:
        if current is None:
            self._clear_details()
            return
        rule_id = current.data(0, _RULE_ID_ROLE)
        view = self._views.get(rule_id) if isinstance(rule_id, str) else None
        if view is None:
            self._clear_details()
            return
        self._show_details(view)

    def _clear_details(self) -> None:
        self._title.setText("Select a rule")
        self._meta.setText("")
        self._description.setText("")
        self._rebuild_form(())
        self._current_rule_id = None

    def _show_details(self, view: RuleView) -> None:
        self._current_rule_id = view.rule_id
        self._title.setText(f"<b>{view.title}</b> ({view.rule_id})")
        self._meta.setText(
            f"Severity: {view.severity} · Category: {view.dimension} · Scope: {view.scope}"
        )
        self._description.setText(view.description)
        self._rebuild_form(view.params)

    def _rebuild_form(self, params: Sequence[RuleParamView]) -> None:
        while self._form.rowCount():
            self._form.removeRow(0)
        for param in params:
            self._form.addRow(param.label, self._editor_for(param))

    def _editor_for(self, param: RuleParamView) -> QWidget:
        rule_id = self._current_rule_id or ""
        current = self._params.get(rule_id, {}).get(param.name, param.value)

        def store(value: object) -> None:
            self._params.setdefault(rule_id, {})[param.name] = value

        if param.choices is not None:
            combo = QComboBox(self._form_host)
            combo.addItems([str(choice) for choice in param.choices])
            combo.setCurrentText(str(current))
            combo.currentTextChanged.connect(store)
            return combo
        if param.type_name == "bool":
            box = QCheckBox(self._form_host)
            box.setChecked(bool(current))
            box.toggled.connect(store)
            return box
        if param.type_name == "int":
            spin = QSpinBox(self._form_host)
            spin.setRange(
                int(param.minimum) if param.minimum is not None else -_INT_BOUND,
                int(param.maximum) if param.maximum is not None else _INT_BOUND,
            )
            spin.setValue(int(current) if isinstance(current, (int, float)) else 0)
            spin.valueChanged.connect(store)
            return spin
        if param.type_name == "float":
            dspin = QDoubleSpinBox(self._form_host)
            dspin.setDecimals(3)
            dspin.setRange(
                float(param.minimum) if param.minimum is not None else -float(_INT_BOUND),
                float(param.maximum) if param.maximum is not None else float(_INT_BOUND),
            )
            dspin.setValue(float(current) if isinstance(current, (int, float)) else 0.0)
            dspin.valueChanged.connect(store)
            return dspin
        # collection or str -> line edit; collections use comma-separated text
        edit = QLineEdit(self._form_host)
        edit.setToolTip(param.help)
        if param.type_name == "collection":
            items = current if isinstance(current, (tuple, list)) else ()
            edit.setText(", ".join(str(item) for item in items))
            edit.setPlaceholderText("comma-separated values")
            edit.textChanged.connect(
                lambda text: store(tuple(p.strip() for p in text.split(",") if p.strip()))
            )
        else:
            edit.setText("" if current is None else str(current))
            edit.textChanged.connect(store)
        return edit
