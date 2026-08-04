"""Concrete workers that wrap application services for background execution.

Each adapts a service call's ``on_progress``/``on_batch``/``cancel`` to Qt signals, preserving the
hexagonal rule (the services stay Qt-free). See
``docs/02-architecture/05-concurrency-and-threading.md`` §3.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence

from importdoctor.application.reporting.report_service import ReportContext, ReportService
from importdoctor.application.services.duplicate_service import DuplicateService
from importdoctor.application.services.export_service import ExportService
from importdoctor.application.services.import_service import ImportService
from importdoctor.application.services.recovery_service import RecoveryService, RecoveryStatus
from importdoctor.application.services.session_service import SessionService
from importdoctor.application.services.template_service import TemplateService
from importdoctor.application.services.validation_service import ValidationService
from importdoctor.domain.models.dataset import Dataset
from importdoctor.domain.models.export import ExportOptions
from importdoctor.domain.models.fix import Changeset
from importdoctor.domain.models.schema import HeaderMapping
from importdoctor.domain.models.session import ParseOptions, Session
from importdoctor.domain.models.template import Template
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

    def __init__(
        self,
        service: ValidationService,
        dataset: Dataset,
        params_by_rule: Mapping[str, Mapping[str, object]] | None = None,
        enabled_rule_ids: Collection[str] | None = None,
    ) -> None:
        super().__init__()
        self._service = service
        self._dataset = dataset
        self._params_by_rule = params_by_rule
        self._enabled_rule_ids = enabled_rule_ids

    def execute(self) -> object:
        return self._service.validate(
            self._dataset,
            cancel=self._token,
            params_by_rule=self._params_by_rule,
            on_batch=lambda batch: self.issuesBatch.emit(list(batch)),
            enabled_rule_ids=self._enabled_rule_ids,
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


class ReportWorker(Worker):
    """Runs :meth:`ReportService.export`, streaming progress and honoring cancellation."""

    def __init__(
        self,
        service: ReportService,
        path: str,
        context: ReportContext,
        format_id: str,
        generated_at: float,
    ) -> None:
        super().__init__()
        self._service = service
        self._path = path
        self._context = context
        self._format_id = format_id
        self._generated_at = generated_at

    def execute(self) -> object:
        return self._service.export(
            self._path,
            self._context,
            self._format_id,
            self._generated_at,
            cancel=self._token,
            on_progress=self.progress.emit,
        )


class RestoreWorker(Worker):
    """Runs :meth:`SessionService.restore` (re-parse + replay journal), streaming progress."""

    def __init__(self, service: SessionService, session: Session) -> None:
        super().__init__()
        self._service = service
        self._session = session

    def execute(self) -> object:
        return self._service.restore(
            self._session, cancel=self._token, on_progress=self.progress.emit
        )


class PrepareWorker(Worker):
    """Runs :meth:`TemplateService.prepare` (auto-map or use ``mapping``; then validate)."""

    def __init__(
        self,
        service: TemplateService,
        dataset: Dataset,
        template: Template,
        mapping: HeaderMapping | None = None,
    ) -> None:
        super().__init__()
        self._service = service
        self._dataset = dataset
        self._template = template
        self._mapping = mapping

    def execute(self) -> object:
        return self._service.prepare(
            self._dataset, self._template, mapping=self._mapping, cancel=self._token
        )


class RecoveryRestoreWorker(Worker):
    """Runs :meth:`RecoveryService.restore` (re-parse + replay snapshot/journal)."""

    def __init__(self, service: RecoveryService, status: RecoveryStatus) -> None:
        super().__init__()
        self._service = service
        self._status = status

    def execute(self) -> object:
        return self._service.restore(
            self._status, cancel=self._token, on_progress=self.progress.emit, verify_source=False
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
