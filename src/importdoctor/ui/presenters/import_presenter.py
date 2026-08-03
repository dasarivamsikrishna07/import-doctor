"""``ImportPresenter``: runs the import flow on a worker and re-emits its outcome.

Thin glue — it owns no parsing logic; it submits a :class:`ParseWorker` to the
:class:`TaskManager` and forwards the result/error/progress as Qt signals the view binds to.
"""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal

from importdoctor.application.services.import_service import ImportService
from importdoctor.domain.models.session import ParseOptions
from importdoctor.ui.workers.service_workers import ParseWorker
from importdoctor.ui.workers.task_manager import TaskHandle, TaskManager


class ImportPresenter(QObject):
    """Drives :class:`ImportService` off the UI thread."""

    parsed = Signal(object)  # ParseResult
    failed = Signal(object)  # exception
    progress = Signal(int)

    def __init__(
        self, service: ImportService, tasks: TaskManager, parent: QObject | None = None
    ) -> None:
        super().__init__(parent)
        self._service = service
        self._tasks = tasks

    def open(self, path: str, options: ParseOptions | None = None) -> TaskHandle:
        """Start parsing ``path``; returns the task handle (for cancellation)."""
        worker = ParseWorker(self._service, path, options)
        return self._tasks.submit(
            worker,
            kind="parse",
            on_finished=self.parsed.emit,
            on_failed=self.failed.emit,
            on_progress=self.progress.emit,
        )
