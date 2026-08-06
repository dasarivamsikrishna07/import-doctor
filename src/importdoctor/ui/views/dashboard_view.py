"""``DashboardView``: landing screen — health cards, recent sources, quick actions.

A thin shell over the Phase 1-3 services (Module 21). It renders state passed in by a presenter
and translates user gestures into signals; it holds no business logic and calls no services
directly. See ``docs/05-ui-ux/03-screens-and-layouts.md``.
"""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from importdoctor.domain.models.health import HealthScore
from importdoctor.domain.models.session import SourceRef
from importdoctor.ui.views.health_panel import HealthPanel

_PATH_ROLE = Qt.ItemDataRole.UserRole

_SUBTITLE = "Check and repair a spreadsheet before it reaches your systems."

_EMPTY_RECENT = (
    "Files you open will appear here.\n\n"
    "Open one with the button above, or drag a CSV, Excel, JSON, or XML file "
    "anywhere onto this window."
)


class DashboardView(QWidget):
    """The dashboard: quick actions, a recent-sources list, and the health panel."""

    openFileRequested = Signal()
    recentActivated = Signal(str)  # source path

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Dashboard")
        root = QHBoxLayout(self)
        # Content used to sit flush against the window edge and collapse into the top-left
        # corner, leaving three quarters of the window empty. Margins and a trailing stretch
        # give it somewhere to breathe.
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(32)

        # Left column: title, quick actions, recent list.
        left = QVBoxLayout()
        left.setSpacing(12)
        title = QLabel("Import Doctor", self)
        title.setObjectName("AppTitle")
        title.setAccessibleName("Application name")
        subtitle = QLabel(_SUBTITLE, self)
        subtitle.setObjectName("AppSubtitle")
        subtitle.setWordWrap(True)
        left.addWidget(title)
        left.addWidget(subtitle)

        self._open_button = QPushButton("Open a file…", self)
        self._open_button.setObjectName("PrimaryAction")
        self._open_button.setAccessibleName("Open a file")
        self._open_button.setToolTip("Choose a CSV, Excel, JSON, or XML file to check")
        self._open_button.setStatusTip("Choose a file to import and check")
        self._open_button.setMinimumHeight(34)
        self._open_button.clicked.connect(self.openFileRequested)
        actions = QHBoxLayout()
        actions.addWidget(self._open_button)
        actions.addStretch(1)
        left.addLayout(actions)

        left.addWidget(QLabel("Recent", self))
        self._recent = QListWidget(self)
        self._recent.setObjectName("RecentList")
        self._recent.setAccessibleName("Recently opened files")
        self._recent.itemActivated.connect(self._emit_recent)
        left.addWidget(self._recent, 1)

        # A first-run user saw a blank box under a "Recent" heading with nothing to explain
        # it. Say what goes there and what to do instead.
        self._recent_empty = QLabel(_EMPTY_RECENT, self)
        self._recent_empty.setObjectName("RecentEmpty")
        self._recent_empty.setWordWrap(True)
        self._recent_empty.setAlignment(Qt.AlignmentFlag.AlignTop)
        left.addWidget(self._recent_empty, 1)

        # Right column: health panel.
        self._health = HealthPanel(self)

        root.addLayout(left, 2)
        root.addWidget(self._health, 1)

    def set_recent(self, sources: Sequence[SourceRef]) -> None:
        """Populate the recent-sources list, most-recent first (or show the empty state)."""
        self._recent.clear()
        has_any = bool(sources)
        self._recent.setVisible(has_any)
        self._recent_empty.setVisible(not has_any)
        for ref in sources:
            label = ref.display_name or ref.path
            item = QListWidgetItem(label, self._recent)
            item.setData(_PATH_ROLE, ref.path)
            item.setToolTip(ref.path)

    def set_health(self, score: HealthScore | None) -> None:
        """Update the health panel."""
        self._health.set_score(score)

    def _emit_recent(self, item: QListWidgetItem) -> None:
        path = item.data(_PATH_ROLE)
        if isinstance(path, str):
            self.recentActivated.emit(path)
