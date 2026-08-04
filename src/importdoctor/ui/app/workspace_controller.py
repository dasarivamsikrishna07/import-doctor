"""``WorkspaceController``: coordinates the open -> validate -> export workflow.

The presenter that turns user intent into service calls and pushes results into the views. It owns
the active dataset and drives :class:`ImportPresenter` / :class:`ValidationPresenter` (worker
threads) plus the health and export services. Interactive dialogs (file picker, options) are in
the ``prompt_*`` methods; the plain methods take explicit args so the flow is unit-testable.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import cast

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QFileDialog, QMessageBox, QWidget

from importdoctor.application.engine.rule_engine import ValidationReport
from importdoctor.application.services.export_service import ExportService
from importdoctor.application.services.fix_service import FixService
from importdoctor.application.services.health_service import HealthService
from importdoctor.application.services.import_service import ImportService
from importdoctor.application.services.validation_service import ValidationService
from importdoctor.domain.models.dataset import Dataset
from importdoctor.domain.models.export import ExportOptions
from importdoctor.domain.models.issue import Issue
from importdoctor.domain.models.parsing import ParseResult
from importdoctor.domain.models.session import ParseOptions
from importdoctor.domain.ports import RuleRegistry
from importdoctor.ui.presenters.import_presenter import ImportPresenter
from importdoctor.ui.presenters.validation_presenter import ValidationPresenter
from importdoctor.ui.views.data_grid_view import DataGridView
from importdoctor.ui.views.validation_view import ValidationView
from importdoctor.ui.workers.service_workers import ExportWorker
from importdoctor.ui.workers.task_manager import TaskManager

_FORMAT_EXTENSIONS = {
    "csv": ".csv",
    "tsv": ".tsv",
    "xlsx": ".xlsx",
    "json": ".json",
    "xml": ".xml",
}


def _with_extension(path: str, format_id: str) -> str:
    """Ensure ``path`` ends with the extension matching ``format_id`` (so re-import detects it)."""
    ext = _FORMAT_EXTENSIONS.get(format_id, "")
    if ext and not path.lower().endswith(ext):
        return path + ext
    return path


class WorkspaceController(QObject):
    """Drives the import/validate/export flow and updates the views."""

    statusChanged = Signal(str)
    errorRaised = Signal(str)
    exported = Signal(str)  # destination path, after a successful export

    def __init__(
        self,
        *,
        window: QWidget,
        data_grid: DataGridView,
        validation_view: ValidationView,
        imports: ImportService,
        validation: ValidationService,
        health: HealthService,
        export: ExportService,
        registry: RuleRegistry,
        tasks: TaskManager,
        navigate: Callable[[str], None],
        auto_validate: bool = True,
    ) -> None:
        super().__init__(window)
        self._window = window
        self._data_grid = data_grid
        self._validation_view = validation_view
        self._health = health
        self._export = export
        self._registry = registry
        self._tasks = tasks
        self._navigate = navigate
        self._auto_validate = auto_validate

        self._import_presenter = ImportPresenter(imports, tasks, self)
        self._validation_presenter = ValidationPresenter(validation, tasks, self)
        self._dataset: Dataset | None = None
        self._fix_service: FixService | None = None
        self._issues: list[Issue] = []
        self._source_name = ""

        self._import_presenter.parsed.connect(self._on_parsed)
        self._import_presenter.failed.connect(self._on_failed)
        self._validation_presenter.issuesBatch.connect(self._validation_view.on_batch)
        self._validation_presenter.finished.connect(self._on_validated)
        self._validation_presenter.failed.connect(self._on_failed)
        self._data_grid.validateRequested.connect(self.validate)
        self._data_grid.exportRequested.connect(self.prompt_export)
        self._validation_view.explorer.fixAllRequested.connect(self.fix_all)
        self._validation_view.exportRequested.connect(self.prompt_export)

    # --- open / import -----------------------------------------------------------------------

    def open(self, path: str, options: ParseOptions | None = None) -> None:
        """Parse ``path`` on a worker thread; results flow to :meth:`_on_parsed`."""
        from pathlib import Path

        self._source_name = Path(path).name
        self.statusChanged.emit(f"Opening {self._source_name}…")
        self._import_presenter.open(path, options)

    def prompt_open(self, path: str | None = None) -> None:
        """Pick a file (if not given) + options, then open it."""
        if path is None:
            path, _ = QFileDialog.getOpenFileName(
                self._window,
                "Open data file",
                "",
                "Data files (*.csv *.tsv *.xlsx *.xls *.json *.xml);;All files (*)",
            )
        if not path:
            return
        from importdoctor.ui.dialogs.import_options_dialog import ImportOptionsDialog

        dialog = ImportOptionsDialog(path, self._window)
        if dialog.exec():
            self.open(path, dialog.parse_options())

    def _on_parsed(self, result: object) -> None:
        self._dataset = cast(ParseResult, result).dataset
        self._fix_service = FixService(self._dataset, self._registry)
        self._data_grid.set_dataset(self._dataset, source_name=self._source_name)
        self._navigate("data")
        self.statusChanged.emit(f"Opened {self._source_name} ({self._dataset.n_rows():,} rows)")
        if self._auto_validate:
            self.validate()

    # --- validate ----------------------------------------------------------------------------

    def validate(self) -> None:
        """Validate the active dataset; issues stream into the validation screen."""
        if self._dataset is None:
            return
        self._validation_view.start()
        self._navigate("validation")
        self.statusChanged.emit("Validating…")
        self._validation_presenter.validate(self._dataset)

    def _on_validated(self, report: object) -> None:
        validation = cast(ValidationReport, report)
        self._issues = list(validation.issues)
        rows = self._dataset.n_rows() if self._dataset is not None else 0
        score = self._health.compute(
            validation.rule_results,
            rows,
            time.time(),
            total_issues=len(self._issues),
        )
        self._validation_view.on_finished(len(self._issues), score)
        self.statusChanged.emit(f"Validated - {len(self._issues):,} issue(s)")

    # --- fix ---------------------------------------------------------------------------------

    def fix_all(self) -> None:
        """Apply every auto-fixable issue (grouped by rule) to staging, then re-validate."""
        if self._dataset is None or self._fix_service is None or not self._issues:
            return
        by_rule: dict[str, list[Issue]] = {}
        for issue in self._issues:
            by_rule.setdefault(issue.rule_id, []).append(issue)

        fixed_cells = 0
        for rule_id, issues in by_rule.items():
            if self._registry.fixer_for(rule_id) is None:
                continue  # no paired auto-fixer (e.g. "missing required value")
            preview = self._fix_service.bulk_fix(rule_id, issues)
            if self._fix_service.apply(preview):
                fixed_cells += preview.affected_cells

        if fixed_cells:
            self._data_grid.set_dataset(self._dataset, source_name=self._source_name)
            self.statusChanged.emit(f"Fixed {fixed_cells:,} cell(s) - re-validating…")
            self.validate()  # chunks() reflects staging, so the score rises
        else:
            self.statusChanged.emit("No auto-fixable issues in the current results")

    # --- export ------------------------------------------------------------------------------

    def export(self, path: str, options: ExportOptions) -> None:
        """Export the active (staged) dataset to ``path`` on a worker thread."""
        if self._dataset is None:
            return
        worker = ExportWorker(self._export, self._dataset, path, options)
        self.statusChanged.emit(f"Exporting to {path}…")
        self._tasks.submit(
            worker,
            kind="export",
            on_finished=lambda _r: self._on_exported(path),
            on_failed=self._on_failed,
        )

    def _on_exported(self, path: str) -> None:
        self.exported.emit(path)
        self.statusChanged.emit(f"Saved cleaned data to {path}")
        QMessageBox.information(
            self._window,
            "Export complete",
            f"Your cleaned data was saved to:\n\n{path}",
        )

    def prompt_export(self) -> None:
        """Pick a destination + options, then export (extension enforced per format)."""
        if self._dataset is None:
            return
        suggested = (
            self._source_name.rsplit(".", 1)[0] + "-cleaned.csv" if self._source_name else ""
        )
        path, _ = QFileDialog.getSaveFileName(
            self._window,
            "Export cleaned data",
            suggested,
            "CSV (*.csv);;TSV (*.tsv);;Excel (*.xlsx);;JSON (*.json);;XML (*.xml);;All files (*)",
        )
        if not path:
            return
        from importdoctor.ui.dialogs.export_dialog import ExportDialog

        dialog = ExportDialog(path, self._window)
        if dialog.exec():
            options = dialog.export_options()
            self.export(_with_extension(path, options.format_id), options)

    def _on_failed(self, error: object) -> None:
        self.errorRaised.emit(str(error))
        self.statusChanged.emit(f"Failed: {error}")
