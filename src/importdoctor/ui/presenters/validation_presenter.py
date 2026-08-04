"""``ValidationPresenter``: runs validation on a worker, streaming issue batches to the view."""

from __future__ import annotations

from collections.abc import Collection, Mapping

from PySide6.QtCore import QObject, Signal

from importdoctor.application.services.validation_service import ValidationService
from importdoctor.domain.models.dataset import Dataset
from importdoctor.ui.workers.service_workers import ValidateWorker
from importdoctor.ui.workers.task_manager import TaskHandle, TaskManager


class ValidationPresenter(QObject):
    """Drives :class:`ValidationService` off the UI thread."""

    issuesBatch = Signal(list)  # list[Issue], incremental
    finished = Signal(object)  # ValidationReport
    failed = Signal(object)  # exception

    def __init__(
        self, service: ValidationService, tasks: TaskManager, parent: QObject | None = None
    ) -> None:
        super().__init__(parent)
        self._service = service
        self._tasks = tasks

    def validate(
        self,
        dataset: Dataset,
        params_by_rule: Mapping[str, Mapping[str, object]] | None = None,
        enabled_rule_ids: Collection[str] | None = None,
    ) -> TaskHandle:
        """Start validating ``dataset``; issue batches stream via :attr:`issuesBatch`."""
        worker = ValidateWorker(self._service, dataset, params_by_rule, enabled_rule_ids)
        return self._tasks.submit(
            worker,
            kind="validate",
            on_finished=self.finished.emit,
            on_failed=self.failed.emit,
            on_batch=self.issuesBatch.emit,
        )
