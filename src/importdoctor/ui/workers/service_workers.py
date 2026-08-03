"""Concrete workers that wrap application services for background execution.

Each adapts a service call's ``on_progress``/``on_batch``/``cancel`` to Qt signals, preserving the
hexagonal rule (the services stay Qt-free). See
``docs/02-architecture/05-concurrency-and-threading.md`` §3.
"""

from __future__ import annotations

from collections.abc import Sequence

from importdoctor.application.services.duplicate_service import DuplicateService
from importdoctor.application.services.export_service import ExportService
from importdoctor.application.services.import_service import ImportService
from importdoctor.application.services.validation_service import ValidationService
from importdoctor.domain.models.dataset import Dataset
from importdoctor.domain.models.export import ExportOptions
from importdoctor.domain.models.fix import Changeset
from importdoctor.domain.models.session import ParseOptions
from importdoctor.ui.workers.worker import Worker


class ParseWorker(Worker):
    """Runs :meth:`ImportService.open`, streaming progress."""

    def __init__(
        self, service: ImportService, path: str, options: ParseOptions | None = None
    ) -> None:
        super().__init__()
        self._service = service
        self._path = path
        self._options = options

    def execute(self) -> object:
        return self._service.open(
            self._path, self._options, cancel=self._token, on_progress=self.progress.emit
        )


class ValidateWorker(Worker):
    """Runs :meth:`ValidationService.validate`, streaming issue batches."""

    def __init__(self, service: ValidationService, dataset: Dataset) -> None:
        super().__init__()
        self._service = service
        self._dataset = dataset

    def execute(self) -> object:
        return self._service.validate(
            self._dataset,
            cancel=self._token,
            on_batch=lambda batch: self.issuesBatch.emit(list(batch)),
        )


class ExportWorker(Worker):
    """Runs :meth:`ExportService.export`, streaming progress."""

    def __init__(
        self,
        service: ExportService,
        dataset: Dataset,
        path: str,
        options: ExportOptions,
        changeset: Changeset | None = None,
    ) -> None:
        super().__init__()
        self._service = service
        self._dataset = dataset
        self._path = path
        self._options = options
        self._changeset = changeset

    def execute(self) -> object:
        return self._service.export(
            self._dataset,
            self._path,
            self._options,
            cancel=self._token,
            on_progress=self.progress.emit,
            changeset=self._changeset,
        )


class DedupWorker(Worker):
    """Runs :meth:`DuplicateService.detect`."""

    def __init__(
        self, service: DuplicateService, dataset: Dataset, key_columns: Sequence[str]
    ) -> None:
        super().__init__()
        self._service = service
        self._dataset = dataset
        self._key_columns = list(key_columns)

    def execute(self) -> object:
        return self._service.detect(self._dataset, self._key_columns, cancel=self._token)
