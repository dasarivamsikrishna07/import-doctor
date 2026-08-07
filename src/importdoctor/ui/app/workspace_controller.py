"""``WorkspaceController``: coordinates the open -> validate -> export workflow.

The presenter that turns user intent into service calls and pushes results into the views. It owns
the active dataset and drives :class:`ImportPresenter` / :class:`ValidationPresenter` (worker
threads) plus the health and export services. Interactive dialogs (file picker, options) are in
the ``prompt_*`` methods; the plain methods take explicit args so the flow is unit-testable.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path
from typing import cast

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QDialog, QFileDialog, QMessageBox, QWidget

from importdoctor.application.engine.rule_engine import ValidationReport
from importdoctor.application.mapping.mapped_dataset import MappedDatasetView
from importdoctor.application.quality.summary import summarize
from importdoctor.application.reporting.report_service import ReportContext, ReportService
from importdoctor.application.services.duplicate_service import DuplicateReport, DuplicateService
from importdoctor.application.services.export_service import ExportService
from importdoctor.application.services.fix_service import FixPreview, FixService
from importdoctor.application.services.health_service import HealthService
from importdoctor.application.services.import_service import ImportService
from importdoctor.application.services.normalization_service import NormalizationService
from importdoctor.application.services.recovery_service import (
    RecoveryService,
    RecoveryStatus,
    RestoreResult,
)
from importdoctor.application.services.rule_config_service import RuleConfigService
from importdoctor.application.services.session_service import SessionService
from importdoctor.application.services.template_service import PreparationResult, TemplateService
from importdoctor.application.services.validation_service import ValidationService
from importdoctor.constants import SUPPORT_EMAIL
from importdoctor.domain.models.dataset import Dataset
from importdoctor.domain.models.export import ExportOptions, ExportResult
from importdoctor.domain.models.fix import CellEdit, Changeset
from importdoctor.domain.models.health import HealthScore
from importdoctor.domain.models.issue import Issue, Severity
from importdoctor.domain.models.parsing import ParseResult
from importdoctor.domain.models.schema import HeaderMapping
from importdoctor.domain.models.session import ParseOptions, Session
from importdoctor.domain.models.template import ReadinessSummary, Template
from importdoctor.domain.ports import RuleRegistry
from importdoctor.ui.presenters.import_presenter import ImportPresenter
from importdoctor.ui.presenters.validation_presenter import ValidationPresenter
from importdoctor.ui.views.data_grid_view import DataGridView
from importdoctor.ui.views.diff_view import DiffView
from importdoctor.ui.views.duplicate_review_view import DuplicateReviewView
from importdoctor.ui.views.mapping_view import MappingView
from importdoctor.ui.views.quality_dashboard_view import QualityDashboardView
from importdoctor.ui.views.rule_manager_view import RuleManagerView
from importdoctor.ui.views.validation_view import ValidationView
from importdoctor.ui.workers.service_workers import (
    DedupWorker,
    ExportWorker,
    PrepareWorker,
    RecoveryRestoreWorker,
    ReportWorker,
    RestoreWorker,
)
from importdoctor.ui.workers.task_manager import TaskManager

_FORMAT_EXTENSIONS = {
    "csv": ".csv",
    "tsv": ".tsv",
    "xlsx": ".xlsx",
    "json": ".json",
    "xml": ".xml",
}
# Extensions that name a data file rather than part of the user's chosen filename; swapping the
# export format replaces one of these instead of stacking a second extension on top of it.
_DATA_EXTENSIONS = frozenset({".csv", ".tsv", ".txt", ".xlsx", ".xls", ".json", ".xml"})

#: Past this many, listing the duplicate key columns in a status bar stops being readable.
_MAX_NAMED_KEY_COLUMNS = 3


def _with_extension(path: str, format_id: str) -> str:
    """Ensure ``path`` ends with the extension matching ``format_id`` (so re-import detects it).

    A data extension the user carried over from the save dialog is *replaced*, not stacked:
    naming the file ``clean.csv`` and then choosing Excel used to write ``clean.csv.xlsx``.
    An extension we do not recognise is left alone and the right one appended, since it may
    well be part of the name the user meant (``export.2026-q1`` -> ``export.2026-q1.csv``).
    """
    ext = _FORMAT_EXTENSIONS.get(format_id, "")
    if not ext or path.lower().endswith(ext):
        return path
    current = Path(path).suffix.lower()
    if current in _DATA_EXTENSIONS:
        return str(Path(path).with_suffix(ext))
    return path + ext


def _sanitized_note(result: ExportResult | None) -> str:
    """Say so when spreadsheet-safety altered exported values, rather than doing it silently.

    Export neutralises cells a spreadsheet would run as a formula (``docs/03-engine/10-export-
    engine.md`` §11), which also catches ordinary data like "+1 (555) 123-4567". Changing values
    without telling anyone is how a phone column quietly acquires a leading apostrophe.
    """
    if result is None or result.stats.sanitized_cells <= 0:
        return ""
    count = result.stats.sanitized_cells
    cells = "cell" if count == 1 else "cells"
    return (
        f"\n\n{count:,} {cells} began with a character a spreadsheet would treat as a formula "
        "(such as = or +), so a leading apostrophe was added to keep them as text.\n"
        "Choose 'Keep values exactly as they are' under Spreadsheet safety to export them "
        "unchanged."
    )


def _readiness_banner(prep: PreparationResult) -> str:
    """Human-readable 'Ready for import' / not-yet line for the validation and mapping banners.

    ``blockers`` counts ERROR-severity issues in the *data*, not problems with the mapping. The
    banner said "6 blocker(s)" on a mapping screen whose every required field showed "Mapped",
    which reads as an accusation against the mapping. Name the two kinds of problem separately.
    """
    summary = prep.readiness
    if summary.ready:
        return f"✅ Ready for {prep.template.display_name}"
    parts: list[str] = []
    if summary.missing_required:
        parts.append(f"unmapped required field(s): {', '.join(summary.missing_required)}")
    if summary.blockers:
        parts.append(f"{summary.blockers:,} data error(s) to fix")
    if summary.warnings:
        parts.append(f"{summary.warnings:,} warning(s)")
    if not parts:  # not ready, but nothing to name -- say so rather than trailing an em dash
        parts.append("not ready yet")
    return f"⚠️ {prep.template.display_name} — " + "; ".join(parts)


def _combine_changesets(previews: Sequence[FixPreview]) -> Changeset:
    """Merge per-rule preview changesets into one, honoring the one-edit-per-cell invariant.

    If two rules propose an edit for the same cell, the first rule's ``old_value`` and the last
    rule's ``new_value``/``fix_type`` are kept (the fixes apply sequentially, so this reflects
    the net before->after the user will see).
    """
    merged: dict[tuple[int, str], CellEdit] = {}
    for preview in previews:
        for edit in preview.changeset.edits:
            key = (edit.ref.row, edit.ref.column)
            existing = merged.get(key)
            if existing is not None:
                merged[key] = CellEdit(
                    ref=edit.ref,
                    old_value=existing.old_value,
                    new_value=edit.new_value,
                    fix_type=edit.fix_type,
                )
            else:
                merged[key] = edit
    ordered = tuple(sorted(merged.values(), key=lambda e: (e.ref.row, e.ref.column)))
    return Changeset(edits=ordered)


class WorkspaceController(QObject):
    """Drives the import/validate/export flow and updates the views."""

    statusChanged = Signal(str)
    errorRaised = Signal(str)
    exported = Signal(str)  # destination path, after a successful export
    reportExported = Signal(str)  # destination path, after a successful report export
    sessionSaved = Signal(str)  # .iddoc path, after a successful session save
    sessionOpened = Signal(str)  # .iddoc path, after a successful session restore
    prepared = Signal(str)  # template_id, after a successful "prepare for system"
    undoRedoChanged = Signal(bool, bool)  # (can_undo, can_redo) for the Edit menu / diff buttons

    def __init__(
        self,
        *,
        window: QWidget,
        data_grid: DataGridView,
        validation_view: ValidationView,
        diff_view: DiffView,
        duplicate_review: DuplicateReviewView,
        rule_manager: RuleManagerView,
        mapping_view: MappingView,
        quality_view: QualityDashboardView,
        imports: ImportService,
        validation: ValidationService,
        health: HealthService,
        export: ExportService,
        duplicates: DuplicateService,
        reports: ReportService,
        rule_config: RuleConfigService,
        sessions: SessionService,
        recovery: RecoveryService,
        templates: TemplateService,
        normalization: NormalizationService,
        registry: RuleRegistry,
        tasks: TaskManager,
        navigate: Callable[[str], None],
        clock: Callable[[], float] = time.time,
        app_version: str = "0.0.0",
        auto_validate: bool = True,
    ) -> None:
        super().__init__(window)
        self._window = window
        self._data_grid = data_grid
        self._validation_view = validation_view
        self._diff_view = diff_view
        self._duplicate_review = duplicate_review
        self._rule_manager = rule_manager
        self._mapping_view = mapping_view
        self._quality_view = quality_view
        self._health = health
        self._export = export
        self._duplicates = duplicates
        self._reports = reports
        self._rule_config = rule_config
        self._sessions = sessions
        self._recovery = recovery
        self._templates = templates
        self._normalization = normalization
        self._registry = registry
        self._tasks = tasks
        self._navigate = navigate
        self._clock = clock
        self._app_version = app_version
        self._auto_validate = auto_validate

        self._import_presenter = ImportPresenter(imports, tasks, self)
        self._validation_presenter = ValidationPresenter(validation, tasks, self)
        self._dataset: Dataset | None = None
        self._fix_service: FixService | None = None
        self._issues: list[Issue] = []
        #: What the reader found wrong with the file itself, kept apart from rule findings so a
        #: re-validation cannot drop them.
        self._parse_issues: list[Issue] = []
        self._dupe_report: DuplicateReport | None = None
        self._parse_result: ParseResult | None = None
        self._validation_report: ValidationReport | None = None
        self._health_score: HealthScore | None = None
        self._export_result: ExportResult | None = None
        self._export_format_id: str | None = None
        self._active_template: Template | None = None
        self._mapping: HeaderMapping | None = None
        self._readiness: ReadinessSummary | None = None
        self._last_banner = ""
        self._source_name = ""
        self._source_path = ""
        self._recovery_session: Session | None = None

        self._import_presenter.parsed.connect(self._on_parsed)
        self._import_presenter.failed.connect(self._on_failed)
        self._validation_presenter.issuesBatch.connect(self._validation_view.on_batch)
        self._validation_presenter.finished.connect(self._on_validated)
        self._validation_presenter.failed.connect(self._on_failed)
        self._data_grid.validateRequested.connect(self.validate)
        self._data_grid.exportRequested.connect(self.prompt_export)
        self._validation_view.explorer.fixAllRequested.connect(self.fix_all)
        self._validation_view.explorer.issueSelected.connect(self._on_issue_selected)
        self._validation_view.exportRequested.connect(self.prompt_export)
        self._diff_view.undoRequested.connect(self.undo)
        self._diff_view.redoRequested.connect(self.redo)
        self._duplicate_review.mergeAllRequested.connect(self.remove_all_duplicates)
        self._duplicate_review.mergeRequested.connect(self.remove_duplicate_group)
        self._rule_manager.saveRequested.connect(self.save_rule_settings)
        self._rule_manager.cancelRequested.connect(self.reload_rule_settings)
        self._rule_manager.resetRequested.connect(self.reset_rule_settings)
        self._rule_manager.revalidateRequested.connect(self.revalidate_from_rules)
        self._rule_manager.set_rules(self._rule_config.list_rules())
        self._validation_view.adjustMappingRequested.connect(self.open_mapping_editor)
        self._mapping_view.mappingEdited.connect(self._on_mapping_edited)
        self._mapping_view.autoMapRequested.connect(self._on_auto_map)
        self._mapping_view.clearRequested.connect(self._on_clear_mapping)
        self._mapping_view.applyRequested.connect(self._on_apply_mapping)

    # --- open / import -----------------------------------------------------------------------

    def open(self, path: str, options: ParseOptions | None = None) -> None:
        """Parse ``path`` on a worker thread; results flow to :meth:`_on_parsed`."""
        self._source_path = path
        self._source_name = Path(path).name
        self.statusChanged.emit(f"Opening {self._source_name}…")
        self._import_presenter.open(path, options)

    def prompt_open(self, path: str | None = None) -> None:
        """Pick a file (if not given) and open it using detected settings.

        Opening does not stop to ask about encoding, delimiter and header first. Every field in
        that dialog defaults to "Auto-detect", so the overwhelmingly common answer was to press
        OK and get exactly what the parser would have detected anyway — a mandatory click that
        contributed nothing, in front of every drag-and-drop and every recent file. Detection is
        the product's job; :meth:`reopen_with_options` is there for the times it gets it wrong.
        """
        if path is None:
            path, _ = self._choose_source()
        if not path:
            return
        self.open(path)

    def reopen_with_options(self) -> None:
        """Re-open the current file after choosing encoding/delimiter/header by hand."""
        path = self._source_path
        if not path:
            path, _ = self._choose_source()
        if not path:
            return
        from importdoctor.ui.dialogs.import_options_dialog import ImportOptionsDialog

        dialog = ImportOptionsDialog(path, self._window)
        if dialog.exec():
            self.open(path, dialog.parse_options())

    def _choose_source(self) -> tuple[str, str]:
        return QFileDialog.getOpenFileName(
            self._window,
            "Open data file",
            "",
            "Data files (*.csv *.tsv *.xlsx *.xls *.json *.xml);;All files (*)",
        )

    def _on_parsed(self, result: object) -> None:
        self._parse_result = cast(ParseResult, result)
        self._dataset = self._parse_result.dataset
        self._fix_service = FixService(self._dataset, self._registry)
        self._readiness = None  # fresh file: no template/dedup context yet
        self._dupe_report = None
        self._dupe_key_columns: tuple[str, ...] = ()
        self._data_grid.set_dataset(self._dataset, source_name=self._source_name)
        self._begin_recovery()  # baseline snapshot so a crash is recoverable
        self._navigate("data")
        self.statusChanged.emit(f"Opened {self._source_name} ({self._dataset.n_rows():,} rows)")
        # Parse-time findings used to be computed and discarded: nothing read ParseResult.issues,
        # so a row the reader had to skip was recorded in an Issue nobody ever saw. Anything the
        # parser noticed about the file's integrity has to reach the user before its contents do.
        self._parse_issues = list(self._parse_result.issues)
        if self._parse_issues:
            self._announce_parse_issues(self._parse_issues)
        if self._auto_validate:
            self.validate()

    def _announce_parse_issues(self, issues: Sequence[Issue]) -> None:
        """Show what the reader found wrong with the file itself.

        An integrity problem — rows merged by an unterminated quote, a row that could not be
        lined up — is not a data-quality nuance the user can weigh up later. It says the grid
        they are looking at may not match their file, so it is put in front of them.
        """
        blocking = [issue for issue in issues if issue.severity is Severity.ERROR]
        if blocking:
            QMessageBox.warning(
                self._window,
                "This file may not have been read correctly",
                "\n\n".join(issue.message for issue in blocking),
            )
        worst = "problem" if blocking else "note"
        self.statusChanged.emit(
            f"{self._source_name}: {len(issues)} reader {worst}(s) — see the validation list"
        )

    # --- validate ----------------------------------------------------------------------------

    def validate(self, *, navigate: bool = True) -> None:
        """Validate the active dataset; issues stream into the validation screen.

        ``navigate`` is ``False`` for the silent re-validation after a fix/undo, so the user is
        not yanked off the diff screen while health refreshes in the background.
        """
        if self._dataset is None:
            return
        if navigate:
            self._data_grid.clear_fixed()  # a user-initiated run starts from the true state
        self._validation_view.start()
        if navigate:
            self._navigate("validation")
        self.statusChanged.emit("Validating…")
        self._validation_presenter.validate(
            self._dataset,
            params_by_rule=self._rule_config.params_by_rule(),
            enabled_rule_ids=self._rule_config.enabled_rule_ids(),
        )

    def _on_validated(self, report: object) -> None:
        validation = cast(ValidationReport, report)
        self._validation_report = validation
        # Reader findings lead: they describe whether the grid faithfully represents the file,
        # which has to be settled before anything the rules say about its contents matters.
        self._issues = [*self._parse_issues, *validation.issues]
        rows = self._dataset.n_rows() if self._dataset is not None else 0
        score = self._health.compute(
            validation.rule_results,
            rows,
            self._clock(),
            total_issues=len(self._issues),
        )
        self._health_score = score
        # Streaming showed findings arriving one by one; now the totals are known, replace that
        # with the grouped view so a file with tens of thousands of cosmetic findings is still
        # readable. Every issue stays available for highlighting, fixing, and drill-down.
        self._validation_view.explorer.set_grouped_issues(self._issues)
        self._validation_view.on_finished(len(self._issues), score)
        self._data_grid.highlight_issues(self._issues)
        self._refresh_quality()
        self._rule_manager.set_busy(False)
        self.statusChanged.emit(f"Validated - {len(self._issues):,} issue(s)")

    def _refresh_quality(self) -> None:
        """Push a derived quality summary to the dashboard (no re-validation)."""
        duplicate_rows = self._dupe_report.stats.duplicate_rows if self._dupe_report else 0
        self._quality_view.set_summary(
            summarize(
                self._issues,
                self._health_score,
                readiness=self._readiness,
                duplicate_rows=duplicate_rows,
            )
        )

    def _on_issue_selected(self, issue: object) -> None:
        """Jump the data grid to the cell an issue refers to (click-issue -> scroll-to-cell)."""
        if not isinstance(issue, Issue):
            return
        ref = issue.location.as_cell_ref()
        if ref is None:
            return  # dataset/column-only issue: nothing to scroll to
        self._navigate("data")
        self._data_grid.scroll_to_cell(ref.row, ref.column)

    # --- fix ---------------------------------------------------------------------------------

    def fix_all(self) -> None:
        """Preview, confirm, then apply every auto-fixable issue; show the diff and re-validate.

        Bulk repairs are gated by an affected-count confirmation (hard-rule #8) and land the user
        on the Diff screen so every before->after change is visible and reversible.
        """
        if self._dataset is None or self._fix_service is None or not self._issues:
            return
        by_rule: dict[str, list[Issue]] = {}
        for issue in self._issues:
            by_rule.setdefault(issue.rule_id, []).append(issue)

        previews: list[FixPreview] = []
        for rule_id, issues in by_rule.items():
            if self._registry.fixer_for(rule_id) is None:
                continue  # no paired auto-fixer (e.g. "missing required value")
            preview = self._fix_service.bulk_fix(rule_id, issues)
            if preview.affected_cells:
                previews.append(preview)

        # Required-field fills are schema-aware (only where the template declares a safe default).
        if self._active_template is not None and self._mapping is not None:
            fills = self._normalization.fill_required_defaults(
                self._dataset, self._active_template.schema, self._mapping
            )
            if fills:
                previews.append(
                    self._fix_service.preview_from_fixes(fills, label="Fill required defaults")
                )

        planned = _combine_changesets(previews)
        if not planned.edits:
            self.statusChanged.emit("No auto-fixable issues in the current results")
            return

        if not self._confirm_fixes(planned, previews):
            self.statusChanged.emit("Fix cancelled")
            return

        fixed_cells = 0
        for preview in previews:
            if self._fix_service.apply(preview):
                fixed_cells += preview.affected_cells

        if not fixed_cells:
            self.statusChanged.emit("No changes were applied")
            return

        self._data_grid.set_dataset(self._dataset, source_name=self._source_name)
        self._data_grid.mark_fixed([(e.ref.row, e.ref.column) for e in planned.edits])
        self._checkpoint_recovery()
        self._show_diff(planned)
        self.statusChanged.emit(f"Fixed {fixed_cells:,} cell(s) - re-validating…")
        if self._active_template is not None and self._mapping is not None:
            self._revalidate_mapping()  # refresh template validation + normalization suggestions
        else:
            self.validate(navigate=False)  # chunks() reflects staging, so the score rises

    def _confirm_fixes(self, planned: Changeset, previews: Sequence[FixPreview]) -> bool:
        """Show the full before/after preview + per-rule breakdown; return True on Apply."""
        from importdoctor.ui.dialogs.fix_preview_dialog import FixPreviewDialog

        totals: dict[str, int] = {}
        for preview in previews:
            for rule_id, count in preview.per_rule.items():
                totals[rule_id] = totals.get(rule_id, 0) + count
        dialog = FixPreviewDialog(planned, totals, self._window)
        return dialog.exec() == QDialog.DialogCode.Accepted

    def _show_diff(self, changeset: Changeset) -> None:
        """Render ``changeset`` on the Diff screen and navigate to it."""
        self._diff_view.set_changeset(changeset)
        self._navigate("diff")
        self._emit_undo_redo()

    def _emit_undo_redo(self) -> None:
        """Broadcast the current undo/redo availability to the Edit menu and diff buttons."""
        can_undo = self._fix_service.can_undo() if self._fix_service is not None else False
        can_redo = self._fix_service.can_redo() if self._fix_service is not None else False
        self.undoRedoChanged.emit(can_undo, can_redo)
        self._diff_view.set_undo_redo_enabled(can_undo=can_undo, can_redo=can_redo)

    def undo(self) -> None:
        """Revert the last applied fix (reversible command) and refresh health."""
        if self._dataset is None or self._fix_service is None or not self._fix_service.undo():
            return
        self._data_grid.set_dataset(self._dataset, source_name=self._source_name)
        self._checkpoint_recovery()
        self.statusChanged.emit("Undid last fix - re-validating…")
        self.validate(navigate=False)
        self._emit_undo_redo()

    def redo(self) -> None:
        """Re-apply the last undone fix and refresh health."""
        if self._dataset is None or self._fix_service is None or not self._fix_service.redo():
            return
        self._data_grid.set_dataset(self._dataset, source_name=self._source_name)
        self._checkpoint_recovery()
        self.statusChanged.emit("Redid fix - re-validating…")
        self.validate(navigate=False)
        self._emit_undo_redo()

    # --- duplicates --------------------------------------------------------------------------

    def prompt_find_duplicates(self) -> None:
        """Ask which columns identify a duplicate, then scan on those.

        Comparing every column only ever finds byte-identical rows, which is not what a duplicate
        looks like in a real export -- two records for the same customer will differ in an id, a
        timestamp or a stale field. The service has always taken ``key_columns``; this asks.
        """
        if self._dataset is None:
            self.statusChanged.emit("Open a file before looking for duplicates")
            return
        from importdoctor.ui.dialogs.duplicate_key_dialog import DuplicateKeyDialog

        dialog = DuplicateKeyDialog([c.name for c in self._dataset.columns], self._window)
        if self._dupe_key_columns:  # offer back whatever was chosen last time
            dialog.set_key_columns(self._dupe_key_columns)
        if not dialog.exec():
            return
        chosen = dialog.key_columns()
        if chosen:
            self.detect_duplicates(chosen)

    def detect_duplicates(self, key_columns: Sequence[str] | None = None) -> None:
        """Scan for duplicate rows on a worker; results -> review screen.

        ``key_columns`` defaults to every column, i.e. exact whole-row duplicates.
        """
        if self._dataset is None:
            return
        columns = list(key_columns) if key_columns else [c.name for c in self._dataset.columns]
        self._dupe_key_columns = tuple(columns)
        worker = DedupWorker(self._duplicates, self._dataset, columns)
        self.statusChanged.emit("Scanning for duplicates…")
        self._tasks.submit(
            worker,
            kind="dedup",
            on_finished=self._on_duplicates,
            on_failed=self._on_failed,
        )

    def _on_duplicates(self, report: object) -> None:
        self._dupe_report = cast(DuplicateReport, report)
        self._duplicate_review.set_report(self._dupe_report)
        self._refresh_quality()
        self._navigate("duplicates")
        stats = self._dupe_report.stats
        if stats.group_count:
            self.statusChanged.emit(
                f"Found {stats.duplicate_rows:,} duplicate row(s) in {stats.group_count:,} group(s)"
                f" — matched on {self._matched_on()}"
            )
        else:
            # "Found 0 duplicate row(s)" reads as "this data is clean", when it may only mean the
            # scan was told to compare a column that differs between copies of the same record.
            # Naming what was compared makes the result something the user can act on.
            self.statusChanged.emit(
                f"No duplicate rows — matched on {self._matched_on()}. "
                "Rows differing in any of those are not duplicates; use Find duplicates again "
                "to compare fewer columns"
            )

    def _matched_on(self) -> str:
        """A short description of the columns the last scan compared."""
        columns = self._dupe_key_columns
        if self._dataset is not None and len(columns) == len(self._dataset.columns):
            return "every column"
        if len(columns) <= _MAX_NAMED_KEY_COLUMNS:
            return ", ".join(columns)
        head = ", ".join(columns[:_MAX_NAMED_KEY_COLUMNS])
        return f"{head} and {len(columns) - _MAX_NAMED_KEY_COLUMNS} more"

    def remove_all_duplicates(self) -> None:
        """Drop every non-survivor row across all detected groups as one reversible command."""
        if self._dupe_report is None:
            return
        candidates = self._duplicates.merge_candidates(self._dupe_report.groups)
        rows = [row for candidate in candidates for row in candidate.dropped_rows]
        self._remove_rows(rows, label=f"Remove {len(set(rows))} duplicate row(s)")

    def remove_duplicate_group(self, group_id: str) -> None:
        """Drop the non-survivor rows of a single group (reversible)."""
        if self._dupe_report is None:
            return
        group = next((g for g in self._dupe_report.groups if g.group_id == group_id), None)
        if group is None:
            return
        (candidate,) = self._duplicates.merge_candidates((group,))
        self._remove_rows(
            list(candidate.dropped_rows), label=f"Remove {len(candidate.dropped_rows)} duplicate(s)"
        )

    def _remove_rows(self, rows: Sequence[int], *, label: str) -> None:
        """Commit a reversible row removal, then refresh grid, duplicates, and health."""
        if self._dataset is None or self._fix_service is None:
            return
        if not self._fix_service.drop_rows(rows, label):
            self.statusChanged.emit("No duplicate rows to remove")
            return
        self._data_grid.set_dataset(self._dataset, source_name=self._source_name)
        self._checkpoint_recovery()
        self.statusChanged.emit(f"{label} - rescanning…")
        self._emit_undo_redo()
        self.validate(navigate=False)
        self.detect_duplicates()  # refresh the review view with fresh (post-removal) indices

    # --- rule manager ------------------------------------------------------------------------

    def save_rule_settings(self) -> None:
        """Persist the working-copy rule settings and silently re-validate."""
        self._persist_rule_settings()
        self.statusChanged.emit("Rule settings saved")
        if self._dataset is not None:
            self.validate(navigate=False)

    def revalidate_from_rules(self) -> None:
        """Persist rule settings and re-run validation (progress shows on the validation screen)."""
        self._persist_rule_settings()
        if self._dataset is None:
            self.statusChanged.emit("Open a file to validate")
            return
        self._rule_manager.set_busy(True)
        self.validate()

    def reload_rule_settings(self) -> None:
        """Discard working-copy edits by reloading the persisted state (Cancel)."""
        self._rule_manager.set_rules(self._rule_config.list_rules())
        self.statusChanged.emit("Rule changes discarded")

    def reset_rule_settings(self) -> None:
        """Reset all rules to their defaults and re-validate."""
        self._rule_config.reset_defaults()
        self._rule_manager.set_rules(self._rule_config.list_rules())
        self.statusChanged.emit("Rules reset to defaults")
        if self._dataset is not None:
            self.validate(navigate=False)

    def _persist_rule_settings(self) -> None:
        """Save the view's working copy through the service, then reflect the coerced result."""
        try:
            self._rule_config.save(self._rule_manager.enabled_ids(), self._rule_manager.params())
        except Exception as exc:  # surfaced as a plain message; nothing is half-saved
            self._on_failed(exc)
            return
        self._rule_manager.set_rules(self._rule_config.list_rules())

    # --- export ------------------------------------------------------------------------------

    def export(self, path: str, options: ExportOptions) -> None:
        """Export the active (staged) dataset to ``path`` on a worker thread."""
        if self._dataset is None:
            return
        self._export_format_id = options.format_id
        worker = ExportWorker(self._export, self._export_dataset(self._dataset), path, options)
        self.statusChanged.emit(f"Exporting to {path}…")
        self._tasks.submit(
            worker,
            kind="export",
            on_finished=lambda result: self._on_exported(path, result),
            on_failed=self._on_failed,
        )

    def _on_exported(self, path: str, result: object = None) -> None:
        if isinstance(result, ExportResult):
            self._export_result = result
        self.exported.emit(path)
        self.statusChanged.emit(f"Saved cleaned data to {path}")
        QMessageBox.information(
            self._window,
            "Export complete",
            f"Your cleaned data was saved to:\n\n{path}{_sanitized_note(self._export_result)}",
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
        if not dialog.exec():
            return
        options = dialog.export_options()
        destination = _with_extension(path, options.format_id)
        # The save dialog already asked before it handed back `path`, so that consent stands.
        # Choosing a format can move the destination to a *different* file, though, and nobody
        # has been asked about that one -- so ask, rather than quietly replacing it.
        if destination != path and Path(destination).exists():
            answer = QMessageBox.question(
                self._window,
                "Replace file?",
                f"{Path(destination).name} already exists.\n\nReplace it?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer is not QMessageBox.StandardButton.Yes:
                return
        self.export(destination, replace(options, overwrite=True))

    # --- sessions ----------------------------------------------------------------------------

    def prompt_save_session(self) -> None:
        """Pick a ``.iddoc`` destination and save the current session."""
        if self._dataset is None:
            self.statusChanged.emit("Open a file before saving a session")
            return
        suggested = self._source_name.rsplit(".", 1)[0] + ".iddoc" if self._source_name else ""
        path, _ = QFileDialog.getSaveFileName(
            self._window,
            "Save session",
            suggested,
            "Import Doctor session (*.iddoc);;All files (*)",
        )
        if not path:
            return
        if not path.lower().endswith(".iddoc"):
            path += ".iddoc"
        self.save_session(path)

    def save_session(self, path: str) -> None:
        """Capture source ref + parse options + committed edits and write a ``.iddoc``."""
        if self._dataset is None or self._parse_result is None or not self._source_path:
            return
        fmt = self._parse_result.effective_options.format_id or ""
        source_ref = self._sessions.describe_source(self._source_path, fmt)
        journal = self._fix_service.cell_edit_journal() if self._fix_service is not None else ()
        session = self._sessions.capture(source_ref, self._parse_result.effective_options, journal)
        try:
            self._sessions.save(session, path)
        except Exception as exc:  # surfaced as a plain message; nothing is half-written (atomic)
            self._on_failed(exc)
            return
        if self._fix_service is not None:
            self._fix_service.mark_saved()
        self.sessionSaved.emit(path)
        self.statusChanged.emit(f"Session saved to {path}")

    def prompt_open_session(self) -> None:
        """Pick a ``.iddoc`` file and restore it."""
        path, _ = QFileDialog.getOpenFileName(
            self._window,
            "Open session",
            "",
            "Import Doctor session (*.iddoc);;All files (*)",
        )
        if path:
            self.open_session(path)

    def open_session(self, path: str) -> None:
        """Load a ``.iddoc`` and restore its workspace (re-parse + replay) on a worker thread."""
        try:
            session = self._sessions.open(path)
        except Exception as exc:
            self._on_failed(exc)
            return
        worker = RestoreWorker(self._sessions, session)
        self.statusChanged.emit(f"Restoring session from {path}…")
        self._tasks.submit(
            worker,
            kind="restore",
            on_finished=lambda result: self._on_session_restored(session, path, result),
            on_failed=self._on_failed,
        )

    def _on_session_restored(self, session: Session, path: str, result: object) -> None:
        parse_result = cast(ParseResult, result)
        self._parse_result = parse_result
        self._dataset = parse_result.dataset
        self._fix_service = FixService(self._dataset, self._registry)
        self._fix_service.seed_journal(session.fix_journal)  # rehydrate undo history + baseline
        self._source_path = session.source_ref.path
        self._source_name = session.source_ref.display_name or session.source_ref.path
        self._data_grid.set_dataset(self._dataset, source_name=self._source_name)
        self._begin_recovery()  # protect the restored workspace
        self._navigate("data")
        self._emit_undo_redo()
        self.sessionOpened.emit(path)
        self.statusChanged.emit(f"Session restored ({self._dataset.n_rows():,} rows)")
        if self._auto_validate:
            self.validate()

    # --- templates (prepare for system) ------------------------------------------------------

    def prompt_choose_template(self) -> None:
        """Open the template picker; on selection, prepare the dataset for that system."""
        if self._dataset is None:
            self.statusChanged.emit("Open a file before preparing for a system")
            return
        from importdoctor.ui.dialogs.template_picker_dialog import TemplatePickerDialog

        dialog = TemplatePickerDialog(self._templates.list_templates(), self._window)
        if dialog.exec():
            template_id = dialog.selected_template_id()
            if template_id:
                self.prepare_for_template(template_id)

    def prepare_for_template(self, template_id: str) -> None:
        """Auto-map + validate the active dataset against ``template_id`` on a worker thread."""
        if self._dataset is None:
            return
        template = self._templates.get(template_id)
        if template is None:
            self.statusChanged.emit(f"Unknown template: {template_id}")
            return
        self._data_grid.clear_fixed()  # fresh prepare starts from the true state
        worker = PrepareWorker(self._templates, self._dataset, template)
        self.statusChanged.emit(f"Preparing for {template.display_name}…")
        self._tasks.submit(
            worker,
            kind="prepare",
            on_finished=self._on_prepared,
            on_failed=self._on_failed,
        )

    def _on_prepared(self, result: object) -> None:
        prep = cast(PreparationResult, result)
        self._active_template = prep.template
        self._mapping = prep.mapping
        self._readiness = prep.readiness
        # The report and the score must come from the same run. Leaving this behind meant an
        # exported report paired a health score from the prepare run with rule results from the
        # earlier plain validation, and printed two different issue totals for one dataset.
        self._validation_report = prep.report
        self._issues = list(prep.report.issues)
        self._validation_view.start()
        self._validation_view.on_batch(self._issues)
        rows = self._dataset.n_rows() if self._dataset is not None else 0
        score = self._health.compute(
            prep.report.rule_results, rows, self._clock(), total_issues=len(self._issues)
        )
        self._health_score = score
        # Grouped now the totals are known (see _on_validated).
        self._validation_view.explorer.set_grouped_issues(self._issues)
        self._validation_view.on_finished(len(self._issues), score)
        self._data_grid.highlight_issues(self._issues)
        self._refresh_quality()
        self._last_banner = _readiness_banner(prep)
        self._validation_view.show_readiness(self._last_banner)
        self._navigate("validation")
        self.prepared.emit(prep.template.template_id)
        self.statusChanged.emit(self._last_banner)

    # --- column mapping ----------------------------------------------------------------------

    def open_mapping_editor(self) -> None:
        """Open the column-mapping screen for the active template + current mapping."""
        if self._dataset is None or self._active_template is None or self._mapping is None:
            self.statusChanged.emit("Prepare for a system before adjusting the mapping")
            return
        self._mapping_view.set_context(
            self._active_template,
            [c.name for c in self._dataset.columns],
            self._mapping,
        )
        self._mapping_view.set_readiness(self._last_banner)
        self._navigate("mapping")

    def _on_mapping_edited(self) -> None:
        self._mapping = self._mapping_view.current_mapping()
        self._revalidate_mapping()

    def _on_auto_map(self) -> None:
        if self._dataset is None or self._active_template is None:
            return
        self._mapping = self._templates.auto_map(self._dataset, self._active_template)
        self._mapping_view.set_context(
            self._active_template, [c.name for c in self._dataset.columns], self._mapping
        )
        self._revalidate_mapping()

    def _on_clear_mapping(self) -> None:
        if self._dataset is None or self._active_template is None:
            return
        sources = [c.name for c in self._dataset.columns]
        self._mapping = HeaderMapping(
            schema_id=self._active_template.schema.schema_id,
            pairs=(),
            unmapped_incoming=tuple(sources),
            unmapped_schema=tuple(c.name for c in self._active_template.schema.columns),
        )
        self._mapping_view.set_context(self._active_template, sources, self._mapping)
        self._revalidate_mapping()

    def _on_apply_mapping(self) -> None:
        self._navigate("validation")

    def _revalidate_mapping(self) -> None:
        """Re-run preparation with the current mapping; refresh the mapping + validation screens."""
        if self._dataset is None or self._active_template is None or self._mapping is None:
            return
        worker = PrepareWorker(self._templates, self._dataset, self._active_template, self._mapping)
        self._tasks.submit(
            worker,
            kind="prepare",
            on_finished=self._on_mapping_revalidated,
            on_failed=self._on_failed,
        )

    def _on_mapping_revalidated(self, result: object) -> None:
        # NB: never overwrite self._mapping here — it is authoritative from the editor; a stale
        # worker result must not clobber a newer edit. This only refreshes the displayed report.
        prep = cast(PreparationResult, result)
        self._readiness = prep.readiness
        self._validation_report = prep.report  # keep report and score from the same run
        self._issues = list(prep.report.issues)
        banner = _readiness_banner(prep)
        self._last_banner = banner
        self._mapping_view.set_readiness(banner)
        self._validation_view.start()
        self._validation_view.on_batch(self._issues)
        rows = self._dataset.n_rows() if self._dataset is not None else 0
        score = self._health.compute(
            prep.report.rule_results, rows, self._clock(), total_issues=len(self._issues)
        )
        self._health_score = score
        # Grouped now the totals are known (see _on_validated).
        self._validation_view.explorer.set_grouped_issues(self._issues)
        self._validation_view.on_finished(len(self._issues), score)
        self._data_grid.highlight_issues(self._issues)
        self._validation_view.show_readiness(banner)
        self._refresh_quality()
        self.statusChanged.emit(banner)

    def _export_dataset(self, dataset: Dataset) -> Dataset:
        """The dataset to export: the mapping projection when a mapping (template/header) is set."""
        if self._mapping is None:
            return dataset
        if self._active_template is not None:
            order = [c.name for c in self._active_template.schema.columns]
        else:  # header-normalization mapping: keep source order, use the (renamed) target names
            order = [target for _source, target in self._mapping.pairs]
        view = MappedDatasetView(dataset, self._mapping, order)
        return view if view.columns else dataset

    def normalize_headers(self) -> None:
        """Stage canonicalized column headers (applied at export); not available with a template."""
        if self._dataset is None:
            self.statusChanged.emit("Open a file before normalizing headers")
            return
        if self._active_template is not None:
            self.statusChanged.emit("Header normalization is unavailable with a template active")
            return
        self._mapping = self._normalization.normalize_headers(
            [c.name for c in self._dataset.columns]
        )
        changed = sum(1 for source, target in self._mapping.pairs if source != target)
        self.statusChanged.emit(f"Normalized {changed} header(s) — applied on export")

    # --- crash recovery ----------------------------------------------------------------------

    def offer_recovery(self, status: RecoveryStatus) -> None:
        """Prompt to restore unsaved work from a prior crash (called at startup)."""
        if not status.recoverable or status.session is None:
            return
        name = status.session.source_ref.display_name or status.session.source_ref.path
        answer = QMessageBox.question(
            self._window,
            "Restore unsaved work?",
            f"Import Doctor closed unexpectedly with unsaved work on:\n\n{name}\n\n"
            f"Restore it?\n\nIf this keeps happening, contact {SUPPORT_EMAIL}.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if answer != QMessageBox.StandardButton.Yes:
            self._recovery.discard()
            self.statusChanged.emit("Discarded recovered work")
            return
        worker = RecoveryRestoreWorker(self._recovery, status)
        self.statusChanged.emit("Restoring your unsaved work…")
        self._tasks.submit(
            worker,
            kind="recovery",
            on_finished=lambda result: self._on_recovery_restored(status, result),
            on_failed=self._on_failed,
        )

    def _on_recovery_restored(self, status: RecoveryStatus, result: object) -> None:
        restore_result = cast(RestoreResult, result)
        session = status.session
        if session is None:  # pragma: no cover - guarded by offer_recovery
            return
        self._parse_result = restore_result.parse_result
        self._dataset = restore_result.parse_result.dataset
        self._fix_service = FixService(self._dataset, self._registry)
        self._fix_service.seed_journal(session.fix_journal)
        self._source_path = session.source_ref.path
        self._source_name = session.source_ref.display_name or session.source_ref.path
        self._data_grid.set_dataset(self._dataset, source_name=self._source_name)
        self._begin_recovery()  # fresh baseline for continued protection
        self._navigate("data")
        self._emit_undo_redo()
        self.statusChanged.emit(f"Recovered unsaved work ({self._dataset.n_rows():,} rows)")
        if self._auto_validate:
            self.validate()

    def finish_recovery(self) -> None:
        """Clean-exit path: drop recovery artifacts and release the single-instance lock."""
        self._recovery.finish()

    def _begin_recovery(self) -> None:
        """Write a baseline recovery snapshot for the current workspace (best-effort)."""
        if self._dataset is None or self._parse_result is None or not self._source_path:
            return
        try:
            fmt = self._parse_result.effective_options.format_id or ""
            source_ref = self._sessions.describe_source(self._source_path, fmt, with_hash=False)
            journal = self._fix_service.cell_edit_journal() if self._fix_service is not None else ()
            session = self._sessions.capture(
                source_ref, self._parse_result.effective_options, journal
            )
            self._recovery.start_workspace(session)
        except OSError as exc:
            self._recovery_session = None
            self.statusChanged.emit(f"Crash recovery unavailable: {exc}")
            return
        self._recovery_session = session

    def _checkpoint_recovery(self) -> None:
        """Refresh the recovery snapshot to the current committed edits (best-effort)."""
        if self._recovery_session is None or self._fix_service is None:
            return
        self._recovery_session.fix_journal[:] = list(self._fix_service.cell_edit_journal())
        try:
            self._recovery.checkpoint(self._recovery_session)
        except OSError as exc:
            self.statusChanged.emit(f"Recovery checkpoint failed: {exc}")

    # --- reports -----------------------------------------------------------------------------

    def _report_context(self) -> ReportContext | None:
        """Snapshot the current session into a read-only report context (current staged data)."""
        if self._dataset is None:
            return None
        rule_metadata = tuple(
            self._registry.metadata(rule.rule_id) for rule in self._registry.all_rules()
        )
        return ReportContext(
            dataset=self._dataset,
            source_name=self._source_name,
            app_version=self._app_version,
            validation=self._validation_report,
            health=self._health_score,
            parse_result=self._parse_result,
            export_result=self._export_result,
            export_format_id=self._export_format_id,
            rule_metadata=rule_metadata,
        )

    def export_report(self, path: str, format_id: str = "markdown") -> None:
        """Generate a data-quality report for the current staged run on a worker thread."""
        context = self._report_context()
        if context is None:
            return
        worker = ReportWorker(self._reports, path, context, format_id, self._clock())
        self.statusChanged.emit(f"Generating report → {path}…")
        self._tasks.submit(
            worker,
            kind="report",
            on_finished=lambda _r: self._on_report_exported(path),
            on_failed=self._on_failed,
        )

    def _on_report_exported(self, path: str) -> None:
        self.reportExported.emit(path)
        self.statusChanged.emit(f"Saved report to {path}")
        QMessageBox.information(
            self._window,
            "Report saved",
            f"Your data-quality report was saved to:\n\n{path}",
        )

    def prompt_export_report(self) -> None:
        """Pick a destination, then generate the report (Markdown today)."""
        if self._dataset is None:
            self.statusChanged.emit("Open a file before exporting a report")
            return
        suggested = self._source_name.rsplit(".", 1)[0] + "-report.md" if self._source_name else ""
        path, _ = QFileDialog.getSaveFileName(
            self._window,
            "Export data-quality report",
            suggested,
            "Markdown (*.md);;All files (*)",
        )
        if not path:
            return
        if not path.lower().endswith(".md"):
            path += ".md"
        self.export_report(path)

    def _on_failed(self, error: object) -> None:
        """Report a failed operation.

        Emits rather than showing a dialog: whether a failure warrants interrupting the user is
        a shell decision, wired in the composition root. Keeping the modal out of here also
        keeps the controller testable without a display.
        """
        self.errorRaised.emit(str(error))
        self.statusChanged.emit(f"Failed: {error}")
