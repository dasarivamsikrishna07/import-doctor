"""``FixPreviewDialog``: review before/after changes before applying a bulk fix (Task 7).

Makes "Fix all" trustworthy: instead of a bare count, the user sees the full value-level
changeset (via the existing :class:`DiffTableModel`), a per-rule breakdown, and an affected-count
summary, then chooses Apply or Cancel. Pure view over a :class:`Changeset` — it decides nothing
and mutates nothing; the controller applies on ``Accepted``.
"""

from __future__ import annotations

from collections.abc import Mapping

from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QLabel,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from importdoctor.domain.models.fix import Changeset
from importdoctor.ui.models.diff_table_model import DiffTableModel


class FixPreviewDialog(QDialog):
    """Modal preview of a proposed :class:`Changeset` with Apply / Cancel."""

    def __init__(
        self, changeset: Changeset, per_rule: Mapping[str, int], parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setObjectName("FixPreview")
        self.setWindowTitle("Preview fixes")
        self.resize(640, 460)

        layout = QVBoxLayout(self)
        rows = changeset.affected_rows()
        self._summary = QLabel(
            f"<b>{len(changeset.edits):,}</b> fix(es) across <b>{rows:,}</b> row(s) — "
            "fully reversible after applying (Undo).",
            self,
        )
        self._summary.setWordWrap(True)
        layout.addWidget(self._summary)

        parts = [f"{rule_id}: {per_rule[rule_id]:,}" for rule_id in sorted(per_rule)]
        self._breakdown = QLabel("   ".join(parts) or "No changes", self)
        self._breakdown.setObjectName("FixBreakdown")
        self._breakdown.setWordWrap(True)
        layout.addWidget(self._breakdown)

        self._model = DiffTableModel(changeset, parent=self)
        self._table = QTableView(self)
        self._table.setModel(self._model)
        self._table.setAccessibleName("Proposed changes")
        layout.addWidget(self._table, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel, self)
        self._apply = buttons.addButton("Apply fixes", QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
