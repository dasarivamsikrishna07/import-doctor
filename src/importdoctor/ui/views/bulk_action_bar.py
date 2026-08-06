"""``BulkActionBar``: affected-count confirmation strip for bulk fixes (Module 24).

Renders the count of matching issues and offers Fix all / Ignore. It emits intent only — the
service computes the preview and applies (with the affected-count confirmation the domain requires
for bulk operations).
"""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QWidget


class BulkActionBar(QWidget):
    """A compact bar summarizing a selection and offering bulk actions."""

    fixAllRequested = Signal()
    ignoreRequested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("BulkActionBar")
        layout = QHBoxLayout(self)
        self._label = QLabel("", self)
        self._label.setAccessibleName("Selected issue count")
        self._fix_all = QPushButton("Fix all", self)
        self._fix_all.setAccessibleName("Fix all issues")
        self._fix_all.setToolTip("Apply every available fix, with a preview first")
        self._fix_all.setStatusTip("Preview and apply every fix that can be made automatically")
        self._ignore = QPushButton("Ignore", self)
        self._ignore.setAccessibleName("Ignore selected issues")
        self._ignore.setToolTip("Hide these issues without changing the data")
        self._ignore.setStatusTip("Dismiss the selected issues; the data is left untouched")
        self._fix_all.clicked.connect(self.fixAllRequested)
        self._ignore.clicked.connect(self.ignoreRequested)
        layout.addWidget(self._label, 1)
        layout.addWidget(self._fix_all)
        layout.addWidget(self._ignore)
        self.set_count(0)

    def set_grouped_count(self, issues: int, rows: int) -> None:
        """Report the issue total and how many lines stand for it.

        Showing only the row count next to a header reading "183 issue(s)" left the two
        numbers contradicting each other with no way to reconcile them.
        """
        if rows and rows != issues:
            self._label.setText(f"{issues:,} issue(s) in {rows:,} group(s)")
        else:
            self.set_count(issues)

    def set_count(self, count: int) -> None:
        """Update the summary and enable actions only when there is something to act on."""
        self._label.setText(f"{count:,} matching issue(s)")
        self._fix_all.setEnabled(count > 0)
        self._ignore.setEnabled(count > 0)
