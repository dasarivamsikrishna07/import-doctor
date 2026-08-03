"""``NotificationCenter``: transient toast notifications (Module 33).

A lightweight, in-process toast surface: ``notify(level, message)`` appends a styled entry
(success / info / warning / error) that auto-dismisses after a timeout. Severity is paired with a
label so meaning never depends on color alone (accessibility). See
``docs/05-ui-ux/09-notifications.md``.
"""

from __future__ import annotations

from enum import Enum

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget


class NotificationLevel(Enum):
    """Toast severity; drives the label prefix and styling object name."""

    SUCCESS = "success"
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


_OBJECT_NAME = {
    NotificationLevel.SUCCESS: "SeverityInfo",
    NotificationLevel.INFO: "SeverityInfo",
    NotificationLevel.WARNING: "SeverityWarning",
    NotificationLevel.ERROR: "SeverityError",
}


class NotificationCenter(QWidget):
    """Stacks transient toast labels that auto-dismiss."""

    notified = Signal(str, str)  # level value, message

    def __init__(self, parent: QWidget | None = None, *, default_timeout_ms: int = 4000) -> None:
        super().__init__(parent)
        self.setObjectName("NotificationCenter")
        self._timeout = default_timeout_ms
        self._layout = QVBoxLayout(self)
        self._layout.addStretch(1)
        self._toasts: list[QLabel] = []

    def notify(
        self, level: NotificationLevel, message: str, *, timeout_ms: int | None = None
    ) -> QLabel:
        """Show a toast; it auto-dismisses after ``timeout_ms`` (or the default)."""
        toast = QLabel(f"{level.value.title()}: {message}", self)
        toast.setObjectName(_OBJECT_NAME[level])
        toast.setWordWrap(True)
        self._layout.addWidget(toast)
        self._toasts.append(toast)
        self.notified.emit(level.value, message)
        QTimer.singleShot(
            timeout_ms if timeout_ms is not None else self._timeout, lambda: self._dismiss(toast)
        )
        return toast

    def active_count(self) -> int:
        """Number of toasts currently shown."""
        return len(self._toasts)

    def _dismiss(self, toast: QLabel) -> None:
        if toast in self._toasts:
            self._toasts.remove(toast)
            toast.setParent(None)
            toast.deleteLater()
