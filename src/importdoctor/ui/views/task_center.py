"""``TaskCenter``: a live view of background tasks with cancellation (Module 32).

Renders the :class:`TaskManager`'s active tasks (id + kind) and offers per-task cancel; refreshes
on the manager's ``taskStarted``/``taskFinished``/``taskFailed`` signals. UI over the existing
task manager — no new concurrency logic. See ``docs/05-ui-ux/08-background-tasks.md``.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from importdoctor.ui.workers.task_manager import TaskManager

_TASK_ID_ROLE = Qt.ItemDataRole.UserRole


class TaskCenter(QWidget):
    """Shows active background tasks and lets the user cancel them."""

    def __init__(self, manager: TaskManager, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("TaskCenter")
        self._manager = manager

        layout = QVBoxLayout(self)
        self._empty = QLabel("No background tasks running", self)
        self._empty.setAccessibleName("Task list empty state")
        layout.addWidget(self._empty)

        self._list = QListWidget(self)
        self._list.setAccessibleName("Running tasks")
        layout.addWidget(self._list, 1)

        controls = QHBoxLayout()
        self._cancel = QPushButton("Cancel selected", self)
        self._cancel.setAccessibleName("Cancel the selected task")
        self._cancel.setToolTip("Stop the selected task")
        self._cancel.setStatusTip("Stop the selected background task")
        self._cancel_all = QPushButton("Cancel all", self)
        self._cancel_all.setAccessibleName("Cancel every running task")
        self._cancel_all.setToolTip("Stop every running task")
        self._cancel_all.setStatusTip("Stop every running background task")
        self._cancel.clicked.connect(self._cancel_selected)
        self._cancel_all.clicked.connect(self._manager.cancel_all)
        controls.addStretch(1)
        controls.addWidget(self._cancel)
        controls.addWidget(self._cancel_all)
        layout.addLayout(controls)

        manager.taskStarted.connect(self._refresh)
        manager.taskFinished.connect(self._refresh)
        manager.taskFailed.connect(self._refresh)
        self.refresh()

    def refresh(self) -> None:
        """Re-read the active tasks from the manager."""
        self._list.clear()
        handles = self._manager.active()
        for handle in handles:
            item = QListWidgetItem(f"{handle.kind} — {handle.id}", self._list)
            item.setData(_TASK_ID_ROLE, handle.id)
        self._empty.setVisible(not handles)
        self._cancel.setEnabled(bool(handles))
        self._cancel_all.setEnabled(bool(handles))

    def active_count(self) -> int:
        """Number of tasks currently listed."""
        return self._list.count()

    def _refresh(self, *_: object) -> None:
        self.refresh()

    def _cancel_selected(self) -> None:
        for item in self._list.selectedItems():
            task_id = item.data(_TASK_ID_ROLE)
            if isinstance(task_id, str):
                self._manager.cancel(task_id)
