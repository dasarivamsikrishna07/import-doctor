"""``ValidationView``: progress + health + streamed issues for a validation run (Module 23).

Composes the :class:`IssueExplorerView` and :class:`HealthPanel` with a progress bar and status
line. It renders what a validation presenter streams (progress, issue batches, final report +
health); it holds no validation logic. See ``docs/05-ui-ux/03-screens-and-layouts.md``.
"""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from importdoctor.domain.models.health import HealthScore
from importdoctor.domain.models.issue import Issue
from importdoctor.ui.views.health_panel import HealthPanel
from importdoctor.ui.views.issue_explorer_view import IssueExplorerView


class ValidationView(QWidget):
    """The validation screen: progress/stats, the health panel, and the issue explorer."""

    exportRequested = Signal()
    adjustMappingRequested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("ValidationScreen")
        layout = QVBoxLayout(self)

        header = QHBoxLayout()
        self._status = QLabel("Idle", self)
        self._progress = QProgressBar(self)
        self._progress.setRange(0, 100)
        header.addWidget(self._status, 1)
        header.addWidget(self._progress, 1)
        layout.addLayout(header)

        # Readiness banner for "Prepare for system" (hidden until a preparation runs).
        self._readiness = QLabel("", self)
        self._readiness.setObjectName("ReadinessBanner")
        self._readiness.setWordWrap(True)
        self._readiness.setVisible(False)
        layout.addWidget(self._readiness)

        body = QHBoxLayout()
        self._explorer = IssueExplorerView(self)
        self._health = HealthPanel(self)
        body.addWidget(self._explorer, 3)
        body.addWidget(self._health, 1)
        layout.addLayout(body, 1)

        # Bottom bar: the obvious "get my cleaned file" action after fixing.
        footer = QHBoxLayout()
        self._adjust_mapping = QPushButton("Adjust mapping…", self)
        self._adjust_mapping.setToolTip("Edit how your columns map to the target system")
        self._adjust_mapping.clicked.connect(self.adjustMappingRequested)
        self._export = QPushButton("Export cleaned data…", self)
        self._export.setToolTip("Save the current (fixed) data to a new file")
        self._export.clicked.connect(self.exportRequested)
        footer.addWidget(self._adjust_mapping)
        footer.addStretch(1)
        footer.addWidget(self._export)
        layout.addLayout(footer)

    @property
    def explorer(self) -> IssueExplorerView:
        return self._explorer

    def start(self) -> None:
        """Reset to the running state."""
        self._explorer.set_issues([])
        self._progress.setValue(0)
        self._status.setText("Validating…")
        self._readiness.setVisible(False)

    def show_readiness(self, text: str) -> None:
        """Show the 'Ready for import' / blockers banner (used after Prepare for system)."""
        self._readiness.setText(text)
        self._readiness.setVisible(True)

    def on_progress(self, percent: int) -> None:
        self._progress.setValue(percent)

    def on_batch(self, issues: Sequence[Issue]) -> None:
        """Append a streamed batch of issues."""
        self._explorer.append_batch(issues)

    def on_finished(self, total_issues: int, health: HealthScore | None = None) -> None:
        """Mark the run complete and show the final health score."""
        self._progress.setValue(100)
        self._status.setText(f"Done — {total_issues:,} issue(s)")
        self._health.set_score(health)

    def on_failed(self, message: str) -> None:
        self._status.setText(f"Failed: {message}")
