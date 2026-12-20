"""Tests for the WorkspaceController wiring (open -> grid -> validate -> health -> export).

Uses fake services (no Arrow on a Qt thread) so the flow is deterministic; the real services are
covered by the synchronous application/infrastructure suites.
"""

from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import replace as dataclass_replace
from pathlib import Path
from tempfile import mkdtemp
from typing import cast

import pytest
from PySide6.QtWidgets import QDialog, QWidget
from pytestqt.qtbot import QtBot

from importdoctor.application.engine.rule_engine import (
    BatchCallback,
    ParamsByRule,
    ValidationReport,
)
from importdoctor.application.services.duplicate_service import DuplicateReport
from importdoctor.application.services.export_service import ExportService
from importdoctor.application.services.health_service import HealthService
from importdoctor.application.services.import_service import ImportService
from importdoctor.application.services.validation_service import ValidationService
from importdoctor.domain.models.dataset import Dataset
from importdoctor.domain.models.export import ExportOptions, ExportResult, ExportStats
from importdoctor.domain.models.fix import Changeset
from importdoctor.domain.models.health import Band, DimensionWeights, HealthScore
from importdoctor.domain.models.issue import (
    Issue,
    Location,
    LocationScope,
    Severity,
)
from importdoctor.domain.models.parsing import ParseResult, ParseStats
from importdoctor.domain.models.rule_result import RuleResult
from importdoctor.domain.models.session import ParseOptions
from importdoctor.domain.ports import CancellationToken, ProgressFn
from importdoctor.infrastructure.registry import InMemoryRuleRegistry
from importdoctor.ui.app.workspace_controller import WorkspaceController
from importdoctor.ui.dialogs.fix_preview_dialog import FixPreviewDialog
from importdoctor.ui.views.data_grid_view import DataGridView
from importdoctor.ui.views.diff_view import DiffView
from importdoctor.ui.views.duplicate_review_view import DuplicateReviewView
from importdoctor.ui.views.validation_view import ValidationView
from importdoctor.ui.workers.task_manager import TaskManager
from tests.fakes.fake_dataset import FakeDataset

# --- fakes -----------------------------------------------------------------------------------


class _FakeDataset(FakeDataset):
    """``rows`` rows of a single ``name`` column, every cell ``"x"``."""

    def __init__(self, rows: int = 2) -> None:
        super().__init__(["name"], [["x"]] * rows)


def _fake_parse_result(rows: int = 3) -> ParseResult:
    return ParseResult(
        dataset=_FakeDataset(rows),
        effective_options=ParseOptions(format_id="csv"),
        stats=ParseStats(
            rows_emitted=rows, rows_skipped=0, columns=1, bytes_read=0, encoding_used="utf-8"
        ),
    )


class _FakeImportService(ImportService):
    # The real constructor needs a registry and a dataset factory; this fake uses neither.
    def __init__(self) -> None:
        pass

    def open(
        self,
        path: str,
        options: ParseOptions | None = None,
        cancel: CancellationToken | None = None,
        on_progress: ProgressFn | None = None,
    ) -> ParseResult:
        if str(path).endswith(".bad"):
            from importdoctor.domain.errors import UnsupportedFormatError

            raise UnsupportedFormatError("nope")
        return _fake_parse_result(3)


class _FakeValidationService(ValidationService):
    # The real constructor needs a registry; this fake runs no rules.
    def __init__(self) -> None:
        pass

    def validate(
        self,
        dataset: Dataset,
        cancel: CancellationToken | None = None,
        params_by_rule: ParamsByRule | None = None,
        on_batch: BatchCallback | None = None,
        enabled_rule_ids: Collection[str] | None = None,
    ) -> ValidationReport:
        issue = Issue("r", Severity.WARNING, "w", Location(LocationScope.CELL, 0, "name"))
        if on_batch is not None:
            on_batch([issue])
        return ValidationReport(issues=(issue,), rule_results=())


class _FakeHealthService(HealthService):
    def compute(
        self,
        rule_results: Sequence[RuleResult],
        evaluated_rows: int,
        computed_at: float,
        weights: DimensionWeights | None = None,
        total_issues: int | None = None,
    ) -> HealthScore:
        return HealthScore(
            overall=80.0,
            band=Band.FAIR,
            dimensions=(),
            total_rows=evaluated_rows,
            total_issues=total_issues or 0,
            computed_at=computed_at,
            config_hash="x",
        )


class _RecordingExportService(ExportService):
    # The real constructor needs a registry; this fake writes nothing.
    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    def export(
        self,
        dataset: Dataset,
        path: str,
        options: ExportOptions,
        cancel: CancellationToken | None = None,
        on_progress: ProgressFn | None = None,
        changeset: Changeset | None = None,
    ) -> ExportResult:
        self.calls.append((path, options.format_id))
        return ExportResult(path=path, stats=ExportStats(0, 0, 0))


def _make(
    qtbot: QtBot, *, auto_validate: bool = True, tmp_path: Path | None = None
) -> tuple[
    WorkspaceController,
    DataGridView,
    ValidationView,
    DiffView,
    list[str],
    _RecordingExportService,
]:
    from importdoctor.application.config.settings import Settings
    from importdoctor.application.reporting.markdown_report_renderer import MarkdownReportRenderer
    from importdoctor.application.reporting.report_service import ReportService
    from importdoctor.application.services.duplicate_service import DuplicateService
    from importdoctor.application.services.import_service import ImportService
    from importdoctor.application.services.normalization_service import NormalizationService
    from importdoctor.application.services.recovery_service import RecoveryService
    from importdoctor.application.services.rule_config_service import RuleConfigService
    from importdoctor.application.services.schema_service import SchemaService
    from importdoctor.application.services.session_service import SessionService
    from importdoctor.application.services.template_service import TemplateService
    from importdoctor.infrastructure.dataset.arrow_dataset import ArrowDatasetFactory
    from importdoctor.infrastructure.duplicates.exact_detector import ExactDuplicateDetector
    from importdoctor.infrastructure.persistence.app_lock import AppLock
    from importdoctor.infrastructure.persistence.config_store import FileConfigStore
    from importdoctor.infrastructure.persistence.journal import NdjsonJournal
    from importdoctor.infrastructure.persistence.session_store import (
        FileSessionStore,
        compute_sha256,
    )
    from importdoctor.infrastructure.registry import build_default_registry
    from importdoctor.infrastructure.reporting.report_writer import AtomicReportWriter
    from importdoctor.infrastructure.templates.builtin_catalog import BuiltinTemplateCatalog
    from importdoctor.ui.views.mapping_view import MappingView
    from importdoctor.ui.views.quality_dashboard_view import QualityDashboardView
    from importdoctor.ui.views.rule_manager_view import RuleManagerView

    window = QWidget()
    qtbot.addWidget(window)
    grid = DataGridView(window)
    validation = ValidationView(window)
    diff = DiffView(window)
    duplicate_review = DuplicateReviewView(window)
    rule_manager = RuleManagerView(window)
    mapping_view = MappingView(window)
    quality_view = QualityDashboardView(window)
    nav: list[str] = []
    export = _RecordingExportService()
    reports = ReportService([MarkdownReportRenderer()], AtomicReportWriter())
    registry = build_default_registry()
    data_dir = tmp_path if tmp_path is not None else Path(mkdtemp())
    rule_config = RuleConfigService(registry, Settings(FileConfigStore(data_dir / "config.json")))
    session_store = FileSessionStore(data_dir)
    session_imports = ImportService(registry, ArrowDatasetFactory())
    sessions = SessionService(session_store, session_imports, source_hasher=compute_sha256)
    recovery = RecoveryService(
        AppLock(data_dir / "app.lock"),
        NdjsonJournal(data_dir / "journal.ndjson"),
        session_store,
        sessions,
    )
    normalization = NormalizationService()
    templates = TemplateService(BuiltinTemplateCatalog(), SchemaService(), normalization)
    controller = WorkspaceController(
        window=window,
        data_grid=grid,
        validation_view=validation,
        diff_view=diff,
        duplicate_review=duplicate_review,
        rule_manager=rule_manager,
        mapping_view=mapping_view,
        quality_view=quality_view,
        imports=_FakeImportService(),
        validation=_FakeValidationService(),
        health=_FakeHealthService(),
        export=export,
        duplicates=DuplicateService(ExactDuplicateDetector()),
        reports=reports,
        rule_config=rule_config,
        sessions=sessions,
        recovery=recovery,
        templates=templates,
        normalization=normalization,
        registry=registry,
        tasks=TaskManager(),
        navigate=nav.append,
        app_version="1.2.3-test",
        auto_validate=auto_validate,
    )
    return controller, grid, validation, diff, nav, export


def test_open_populates_grid_and_navigates(qtbot: QtBot) -> None:
    controller, grid, _validation, _diff, nav, _export = _make(qtbot, auto_validate=False)
    with qtbot.waitSignal(controller.statusChanged, timeout=3000):
        controller.open("/data/people.csv")
    qtbot.waitUntil(lambda: "data" in nav, timeout=3000)
    assert grid._model.rowCount() == 3  # dataset rendered


def test_open_auto_validates_and_updates_health(qtbot: QtBot) -> None:
    controller, _grid, validation, _diff, nav, _export = _make(qtbot, auto_validate=True)
    # open -> auto-validate -> health computed and issues streamed.
    controller.open("/data/people.csv")
    qtbot.waitUntil(lambda: "validation" in nav, timeout=5000)
    qtbot.waitUntil(lambda: validation.explorer.visible_count() >= 1, timeout=5000)
    assert validation._health._score_label.text() == "80"


def test_open_failure_raises_error(qtbot: QtBot) -> None:
    controller, _grid, _validation, _diff, _nav, _export = _make(qtbot, auto_validate=False)
    with qtbot.waitSignal(controller.errorRaised, timeout=3000) as blocker:
        controller.open("/data/thing.bad")
    assert "nope" in blocker.args[0]


def test_export_invokes_service(qtbot: QtBot, monkeypatch: pytest.MonkeyPatch) -> None:
    from PySide6.QtWidgets import QMessageBox

    from importdoctor.domain.models.export import ExportOptions

    # The success confirmation is modal; stub it so the test doesn't block.
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: None)

    controller, _grid, _validation, _diff, _nav, export = _make(qtbot, auto_validate=False)
    with qtbot.waitSignal(controller.statusChanged, timeout=3000):
        controller.open("/data/people.csv")
    qtbot.waitUntil(lambda: controller._dataset is not None, timeout=3000)
    with qtbot.waitSignal(controller.exported, timeout=3000) as blocker:
        controller.export("/out/clean.csv", ExportOptions(format_id="csv", overwrite=True))
    assert export.calls == [("/out/clean.csv", "csv")]
    assert blocker.args == ["/out/clean.csv"]


def test_validate_without_dataset_is_noop(qtbot: QtBot) -> None:
    controller, _grid, _validation, _diff, nav, _export = _make(qtbot, auto_validate=False)
    controller.validate()  # no dataset loaded
    assert nav == []


def _dupe_report(controller: WorkspaceController) -> DuplicateReport:
    """The controller's duplicate report, which the caller has already waited for."""
    report = controller._dupe_report
    assert report is not None
    return report


def _inject_whitespace_case(
    qtbot: QtBot, tmp_path: Path, *, auto_validate: bool = False
) -> tuple[
    tuple[
        WorkspaceController,
        DataGridView,
        ValidationView,
        DiffView,
        list[str],
        _RecordingExportService,
    ],
    Dataset,
]:
    """A controller with a real dataset/FixService and one trailing-whitespace issue queued."""
    from importdoctor.application.services.fix_service import FixService
    from importdoctor.application.services.import_service import ImportService
    from importdoctor.domain.models.issue import Location, LocationScope
    from importdoctor.infrastructure.dataset.arrow_dataset import ArrowDatasetFactory
    from importdoctor.infrastructure.registry import build_default_registry

    registry = build_default_registry()
    csv = tmp_path / "d.csv"
    csv.write_text('name\n"alice "\n', encoding="utf-8")  # trailing whitespace
    dataset = ImportService(registry, ArrowDatasetFactory()).open(str(csv)).dataset

    result = _make(qtbot, auto_validate=auto_validate)
    controller = result[0]
    controller._dataset = dataset
    controller._fix_service = FixService(dataset, registry)
    controller._registry = registry
    controller._issues = [
        Issue(
            "whitespace.trim",
            Severity.WARNING,
            "Value has surrounding whitespace",
            Location(LocationScope.CELL, 0, "name"),
        )
    ]
    return result, dataset


def test_fix_all_confirmed_cleans_and_shows_diff(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:

    # Confirm the affected-count dialog (hard-rule #8).
    monkeypatch.setattr(FixPreviewDialog, "exec", lambda self: QDialog.DialogCode.Accepted)
    (controller, _grid, _validation, diff, nav, _export), dataset = _inject_whitespace_case(
        qtbot, tmp_path
    )

    assert dataset.get(0, "name") == "alice "  # before
    with qtbot.waitSignal(controller.undoRedoChanged, timeout=1000) as sig:
        controller.fix_all()
    assert dataset.get(0, "name") == "alice"  # trimmed on the staging overlay
    assert "diff" in nav  # landed on the diff screen
    assert diff._model.rowCount() == 1  # one edit rendered
    assert sig.args == [True, False]  # undo now available, redo not


def test_fix_all_cancelled_leaves_data_unchanged(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:

    monkeypatch.setattr(FixPreviewDialog, "exec", lambda self: QDialog.DialogCode.Rejected)
    (controller, _grid, _validation, _diff, nav, _export), dataset = _inject_whitespace_case(
        qtbot, tmp_path
    )

    with qtbot.waitSignal(controller.statusChanged, timeout=1000) as blocker:
        controller.fix_all()
    assert dataset.get(0, "name") == "alice "  # untouched
    assert "diff" not in nav
    assert "cancelled" in blocker.args[0].lower()


def test_undo_reverts_applied_fix(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:

    monkeypatch.setattr(FixPreviewDialog, "exec", lambda self: QDialog.DialogCode.Accepted)
    (controller, _grid, _validation, _diff, _nav, _export), dataset = _inject_whitespace_case(
        qtbot, tmp_path
    )
    controller.fix_all()
    assert dataset.get(0, "name") == "alice"
    with qtbot.waitSignal(controller.undoRedoChanged, timeout=1000) as sig:
        controller.undo()
    assert dataset.get(0, "name") == "alice "  # reverted
    assert sig.args == [False, True]  # nothing to undo, redo available


def test_issue_click_navigates_to_data_and_selects_cell(qtbot: QtBot) -> None:
    controller, grid, _validation, _diff, nav, _export = _make(qtbot, auto_validate=False)
    with qtbot.waitSignal(controller.statusChanged, timeout=3000):
        controller.open("/data/people.csv")  # fake dataset with a 'name' column
    qtbot.waitUntil(lambda: controller._dataset is not None, timeout=3000)
    issue = Issue("r", Severity.WARNING, "w", Location(LocationScope.CELL, 0, "name"))
    controller._on_issue_selected(issue)
    assert "data" in nav
    assert grid._table.currentIndex().row() == 0


def test_issue_click_dataset_scope_is_noop(qtbot: QtBot) -> None:
    controller, _grid, _validation, _diff, nav, _export = _make(qtbot, auto_validate=False)
    before = list(nav)
    controller._on_issue_selected(Issue("r", Severity.ERROR, "m", Location(LocationScope.DATASET)))
    assert nav == before  # nothing to scroll to → no navigation


def test_validation_highlights_problem_cells(qtbot: QtBot) -> None:
    from PySide6.QtCore import Qt

    controller, grid, _validation, _diff, _nav, _export = _make(qtbot, auto_validate=True)
    controller.open("/data/people.csv")  # fake validation flags (0, 'name')
    qtbot.waitUntil(
        lambda: (
            grid._model.data(grid._model.index(0, 0), Qt.ItemDataRole.BackgroundRole) is not None
        ),
        timeout=5000,
    )


def test_fix_all_marks_fixed_cells(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:

    monkeypatch.setattr(FixPreviewDialog, "exec", lambda self: QDialog.DialogCode.Accepted)
    (controller, grid, _validation, _diff, _nav, _export), _dataset = _inject_whitespace_case(
        qtbot, tmp_path
    )
    controller.fix_all()
    assert (0, "name") in grid._model._fixed  # the trimmed cell is flagged as just-fixed


def test_quality_dashboard_updates_after_validate(qtbot: QtBot) -> None:
    controller, _grid, _validation, _diff, _nav, _export = _make(qtbot, auto_validate=True)
    controller.open("/data/people.csv")  # fake validation -> one WARNING issue
    qtbot.waitUntil(lambda: controller._quality_view.value_of("total_issues") == "1", timeout=5000)
    assert controller._quality_view.value_of("warnings") == "1"
    assert controller._quality_view.ready_text() == "— No target system"  # no template


def test_quality_dashboard_after_prepare(qtbot: QtBot, tmp_path: Path) -> None:
    from tests.fakes.fake_dataset import FakeDataset

    controller, *_ = _make(qtbot, auto_validate=False, tmp_path=tmp_path)
    controller._dataset = FakeDataset(["Email", "First Name"], [["A@B.COM", "Al"]])
    with qtbot.waitSignal(controller.prepared, timeout=5000):
        controller.prepare_for_template("hubspot.contacts")
    assert int(controller._quality_view.value_of("normalization_opportunities")) >= 1
    assert "Ready for import" in controller._quality_view.ready_text()  # Email mapped, no blockers


def test_quality_dashboard_after_dedup(qtbot: QtBot, tmp_path: Path) -> None:
    from tests.fakes.fake_dataset import FakeDataset

    controller, *_ = _make(qtbot, auto_validate=False, tmp_path=tmp_path)
    controller._dataset = FakeDataset(["name"], [["alice"], ["bob"], ["alice"]])  # 1 dup row
    with qtbot.waitSignal(controller.statusChanged, timeout=5000):
        controller.detect_duplicates()
    qtbot.waitUntil(lambda: controller._quality_view.value_of("duplicates") == "1", timeout=5000)


def test_fix_all_no_fixer_is_graceful(qtbot: QtBot) -> None:
    controller, _grid, _validation, _diff, _nav, _export = _make(qtbot, auto_validate=False)
    controller._dataset = _FakeDataset()
    from importdoctor.application.services.fix_service import FixService
    from importdoctor.infrastructure.registry import build_default_registry

    controller._fix_service = FixService(_FakeDataset(), build_default_registry())
    controller._issues = [
        Issue("no.such.rule", Severity.WARNING, "x", Location(LocationScope.CELL, 0, "name"))
    ]
    with qtbot.waitSignal(controller.statusChanged, timeout=1000) as blocker:
        controller.fix_all()  # rule has no fixer -> graceful message, no crash
    assert "No auto-fixable" in blocker.args[0]


def test_detect_and_remove_duplicates_end_to_end(qtbot: QtBot, tmp_path: Path) -> None:
    # Real dataset with an exact-duplicate row + real DuplicateService/FixService.
    from importdoctor.application.services.fix_service import FixService
    from importdoctor.application.services.import_service import ImportService
    from importdoctor.infrastructure.dataset.arrow_dataset import ArrowDatasetFactory
    from importdoctor.infrastructure.registry import build_default_registry

    registry = build_default_registry()
    csv = tmp_path / "dupes.csv"
    csv.write_text("name,city\nalice,NYC\nbob,LA\nalice,NYC\n", encoding="utf-8")  # row 2 dup of 0
    dataset = ImportService(registry, ArrowDatasetFactory()).open(str(csv)).dataset

    controller, _grid, _validation, _diff, _nav, _export = _make(qtbot, auto_validate=False)
    controller._dataset = dataset
    controller._fix_service = FixService(dataset, registry)

    # Detect (runs on a worker) -> review populated + navigated.
    with qtbot.waitSignal(controller.statusChanged, timeout=5000):
        controller.detect_duplicates()
    qtbot.waitUntil(lambda: controller._dupe_report is not None, timeout=5000)
    assert _dupe_report(controller).stats.duplicate_rows == 1
    assert dataset.n_rows() == 3

    # Remove all duplicates -> the duplicate row is gone (reversibly).
    with qtbot.waitSignal(controller.undoRedoChanged, timeout=5000):
        controller.remove_all_duplicates()
    qtbot.waitUntil(lambda: dataset.n_rows() == 2, timeout=5000)
    assert [dataset.get(r, "name") for r in range(2)] == ["alice", "bob"]

    # Undo restores the removed row.
    controller.undo()
    qtbot.waitUntil(lambda: dataset.n_rows() == 3, timeout=5000)


def test_export_report_writes_file_end_to_end(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from pathlib import Path

    from PySide6.QtWidgets import QMessageBox

    from importdoctor.application.services.import_service import ImportService
    from importdoctor.infrastructure.dataset.arrow_dataset import ArrowDatasetFactory
    from importdoctor.infrastructure.registry import build_default_registry

    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: None)
    registry = build_default_registry()
    csv = tmp_path / "people.csv"
    csv.write_text("name,email\nalice,a@x.com\nbob,\n", encoding="utf-8")
    dataset = ImportService(registry, ArrowDatasetFactory()).open(str(csv)).dataset

    controller, _grid, _validation, _diff, _nav, _export = _make(qtbot, auto_validate=False)
    controller._dataset = dataset
    controller._source_name = "people.csv"

    out = tmp_path / "report.md"
    with qtbot.waitSignal(controller.reportExported, timeout=5000) as blocker:
        controller.export_report(str(out))
    assert blocker.args == [str(out)]
    text = Path(out).read_text(encoding="utf-8")
    assert "# Data Quality Report" in text
    assert "## Dataset Information" in text
    assert "people.csv" in text


def test_export_report_without_dataset_is_guarded(qtbot: QtBot) -> None:
    controller, _grid, _validation, _diff, _nav, _export = _make(qtbot, auto_validate=False)
    with qtbot.waitSignal(controller.statusChanged, timeout=1000) as blocker:
        controller.prompt_export_report()  # no dataset -> guarded message, no dialog
    assert "Open a file" in blocker.args[0]


def test_save_session_writes_iddoc_and_records_recent(qtbot: QtBot, tmp_path: Path) -> None:
    from importdoctor.application.services.import_service import ImportService
    from importdoctor.infrastructure.dataset.arrow_dataset import ArrowDatasetFactory
    from importdoctor.infrastructure.registry import build_default_registry

    registry = build_default_registry()
    src = tmp_path / "people.csv"
    src.write_text("name\nalice\nbob\n", encoding="utf-8")
    parse = ImportService(registry, ArrowDatasetFactory()).open(str(src))

    controller, *_ = _make(qtbot, auto_validate=False, tmp_path=tmp_path)
    controller._dataset = parse.dataset
    controller._parse_result = parse
    controller._source_path = str(src)
    controller._source_name = "people.csv"

    out = tmp_path / "work.iddoc"
    with qtbot.waitSignal(controller.sessionSaved, timeout=3000) as blocker:
        controller.save_session(str(out))
    assert blocker.args == [str(out)]
    assert out.is_file()
    # the saved source is now in the recent index
    assert str(src) in {ref.path for ref in controller._sessions.recent()}


def test_save_then_restore_round_trip_via_controller(qtbot: QtBot, tmp_path: Path) -> None:
    from importdoctor.application.services.import_service import ImportService
    from importdoctor.infrastructure.dataset.arrow_dataset import ArrowDatasetFactory
    from importdoctor.infrastructure.registry import build_default_registry

    registry = build_default_registry()
    src = tmp_path / "people.csv"
    src.write_text('name\n"alice "\nbob\n', encoding="utf-8")  # row 0 has trailing whitespace
    parse = ImportService(registry, ArrowDatasetFactory()).open(str(src))

    controller, _grid, _validation, _diff, nav, _export = _make(
        qtbot, auto_validate=False, tmp_path=tmp_path
    )
    controller._dataset = parse.dataset
    controller._parse_result = parse
    controller._source_path = str(src)
    controller._source_name = "people.csv"
    # commit a real fix so the journal is non-empty
    from importdoctor.application.services.fix_service import FixService
    from importdoctor.domain.models.issue import Location, LocationScope

    controller._fix_service = FixService(parse.dataset, registry)
    fix_service = controller._fix_service
    assert fix_service is not None
    fix_service.apply(
        fix_service.bulk_fix(
            "whitespace.trim",
            [
                Issue(
                    "whitespace.trim",
                    Severity.WARNING,
                    "w",
                    Location(LocationScope.CELL, 0, "name"),
                )
            ],
        )
    )
    assert parse.dataset.get(0, "name") == "alice"

    out = tmp_path / "work.iddoc"
    controller.save_session(str(out))

    # restore synchronously (avoids depending on worker timing) via the service + handler
    session = controller._sessions.open(str(out))
    result = controller._sessions.restore(session)
    controller._on_session_restored(session, str(out), result)

    assert controller._dataset.get(0, "name") == "alice"  # replayed edit present
    assert controller._fix_service.cell_edit_journal()  # journal rehydrated (re-save safe)
    assert controller._fix_service.is_dirty() is False  # seeded baseline is clean
    assert "data" in nav


def test_open_session_handles_corrupt_file(qtbot: QtBot, tmp_path: Path) -> None:
    controller, *_ = _make(qtbot, auto_validate=False, tmp_path=tmp_path)
    bad = tmp_path / "broken.iddoc"
    bad.write_text("not json", encoding="utf-8")
    with qtbot.waitSignal(controller.errorRaised, timeout=2000):
        controller.open_session(str(bad))  # corrupt -> error surfaced, no crash


def test_save_session_without_dataset_is_guarded(qtbot: QtBot, tmp_path: Path) -> None:
    controller, *_ = _make(qtbot, auto_validate=False, tmp_path=tmp_path)
    with qtbot.waitSignal(controller.statusChanged, timeout=1000) as blocker:
        controller.prompt_save_session()
    assert "Open a file" in blocker.args[0]


def _open_real_file_into_controller(
    controller: WorkspaceController,
    tmp_path: Path,
    content: str = 'name\n"alice "\nbob\n',
) -> tuple[Path, Dataset, InMemoryRuleRegistry]:
    """Load a real parsed dataset + fix service into the controller (bypassing the worker)."""
    from importdoctor.application.services.fix_service import FixService
    from importdoctor.application.services.import_service import ImportService
    from importdoctor.infrastructure.dataset.arrow_dataset import ArrowDatasetFactory
    from importdoctor.infrastructure.registry import build_default_registry

    registry = build_default_registry()
    src = tmp_path / "people.csv"
    src.write_text(content, encoding="utf-8")
    parse = ImportService(registry, ArrowDatasetFactory()).open(str(src))
    controller._dataset = parse.dataset
    controller._parse_result = parse
    controller._fix_service = FixService(parse.dataset, registry)
    controller._source_path = str(src)
    controller._source_name = "people.csv"
    return src, parse.dataset, registry


def test_checkpoint_writes_recoverable_snapshot(qtbot: QtBot, tmp_path: Path) -> None:
    controller, *_ = _make(qtbot, auto_validate=False, tmp_path=tmp_path)
    _open_real_file_into_controller(controller, tmp_path)
    controller._begin_recovery()  # baseline snapshot
    assert controller._sessions.has_recovery() is True  # a recovery snapshot now exists

    # commit a fix + checkpoint -> the snapshot reflects the edit
    from importdoctor.domain.models.issue import Location, LocationScope

    fix_service = controller._fix_service
    assert fix_service is not None
    fix_service.apply(
        fix_service.bulk_fix(
            "whitespace.trim",
            [
                Issue(
                    "whitespace.trim",
                    Severity.WARNING,
                    "w",
                    Location(LocationScope.CELL, 0, "name"),
                )
            ],
        )
    )
    controller._checkpoint_recovery()
    snapshot = controller._sessions.load_recovery()
    assert snapshot is not None
    assert any(e.new_value == "alice" for e in snapshot.fix_journal)  # edit captured in snapshot


def test_finish_recovery_clears_artifacts(qtbot: QtBot, tmp_path: Path) -> None:
    controller, *_ = _make(qtbot, auto_validate=False, tmp_path=tmp_path)
    _open_real_file_into_controller(controller, tmp_path)
    controller._begin_recovery()
    assert controller._sessions.has_recovery() is True
    controller.finish_recovery()
    assert controller._sessions.has_recovery() is False  # clean exit dropped the snapshot


def test_offer_recovery_declined_discards(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:

    from importdoctor.application.services.recovery_service import RecoveryStatus

    controller, *_ = _make(qtbot, auto_validate=False, tmp_path=tmp_path)
    _open_real_file_into_controller(controller, tmp_path)
    controller._begin_recovery()
    session = controller._recovery_session
    assert session is not None
    status = RecoveryStatus(recoverable=True, another_instance=False, session=session)

    from PySide6.QtWidgets import QMessageBox

    # offer_recovery() prompts via the *static* QMessageBox.question; unstubbed it blocks forever.
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.No)
    with qtbot.waitSignal(controller.statusChanged, timeout=1000) as blocker:
        controller.offer_recovery(status)
    assert "Discarded" in blocker.args[0]
    assert controller._sessions.has_recovery() is False  # declined -> artifacts cleared


def test_offer_recovery_accepted_restores(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:

    from importdoctor.application.services.recovery_service import RecoveryStatus

    controller, _grid, _validation, _diff, nav, _export = _make(
        qtbot, auto_validate=False, tmp_path=tmp_path
    )
    _open_real_file_into_controller(controller, tmp_path)
    controller._begin_recovery()
    # commit + checkpoint so there is recovered work
    from importdoctor.domain.models.issue import Location, LocationScope

    fix_service = controller._fix_service
    assert fix_service is not None
    fix_service.apply(
        fix_service.bulk_fix(
            "whitespace.trim",
            [
                Issue(
                    "whitespace.trim",
                    Severity.WARNING,
                    "w",
                    Location(LocationScope.CELL, 0, "name"),
                )
            ],
        )
    )
    controller._checkpoint_recovery()
    status = RecoveryStatus(
        recoverable=True, another_instance=False, session=controller._sessions.load_recovery()
    )

    # accept the prompt, but drive the restore synchronously (avoid worker/pyarrow timing)
    monkeypatch.setattr(FixPreviewDialog, "exec", lambda self: QDialog.DialogCode.Accepted)
    result = controller._recovery.restore(status, verify_source=False)
    controller._on_recovery_restored(status, result)
    assert controller._dataset is not None
    assert controller._dataset.get(0, "name") == "alice"  # recovered edit present
    assert "data" in nav


def test_prepare_for_template_shows_readiness(qtbot: QtBot, tmp_path: Path) -> None:
    from tests.fakes.fake_dataset import FakeDataset

    controller, _grid, validation, _diff, nav, _export = _make(
        qtbot, auto_validate=False, tmp_path=tmp_path
    )
    # a clean, complete HubSpot contacts file -> should be "ready"
    controller._dataset = FakeDataset(
        ["Email", "First Name"], [["a@b.com", "Al"], ["c@d.com", "Bo"]]
    )
    with qtbot.waitSignal(controller.prepared, timeout=5000) as blocker:
        controller.prepare_for_template("hubspot.contacts")
    assert blocker.args == ["hubspot.contacts"]
    qtbot.waitUntil(lambda: "validation" in nav, timeout=5000)
    assert "Ready for HubSpot" in validation._readiness.text()
    assert validation._readiness.isVisibleTo(validation) is True


def test_prepare_for_template_flags_blockers(qtbot: QtBot, tmp_path: Path) -> None:
    from tests.fakes.fake_dataset import FakeDataset

    controller, _grid, validation, _diff, _nav, _export = _make(
        qtbot, auto_validate=False, tmp_path=tmp_path
    )
    controller._dataset = FakeDataset(["Full Name"], [["Alice"]])  # missing required Email
    with qtbot.waitSignal(controller.prepared, timeout=5000):
        controller.prepare_for_template("hubspot.contacts")
    assert "⚠️" in validation._readiness.text()
    assert "Email" in validation._readiness.text()


def test_prepare_without_dataset_is_guarded(qtbot: QtBot, tmp_path: Path) -> None:
    controller, *_ = _make(qtbot, auto_validate=False, tmp_path=tmp_path)
    with qtbot.waitSignal(controller.statusChanged, timeout=1000) as blocker:
        controller.prompt_choose_template()  # no dataset -> guarded, no dialog
    assert "Open a file" in blocker.args[0]


def test_open_mapping_editor_populates_and_navigates(qtbot: QtBot, tmp_path: Path) -> None:
    from tests.fakes.fake_dataset import FakeDataset

    controller, _grid, _validation, _diff, nav, _export = _make(
        qtbot, auto_validate=False, tmp_path=tmp_path
    )
    controller._dataset = FakeDataset(["E-Mail Address", "First Name"], [["a@b.com", "Al"]])
    with qtbot.waitSignal(controller.prepared, timeout=5000):
        controller.prepare_for_template("hubspot.contacts")
    controller.open_mapping_editor()
    assert "mapping" in nav
    # the mapping editor reflects the auto-mapping (E-Mail Address -> Email)
    assert controller._mapping_view.current_mapping().incoming_for("Email") == "E-Mail Address"


def test_editing_mapping_revalidates(qtbot: QtBot, tmp_path: Path) -> None:
    from tests.fakes.fake_dataset import FakeDataset

    controller, *_ = _make(qtbot, auto_validate=False, tmp_path=tmp_path)
    controller._dataset = FakeDataset(["E-Mail Address", "First Name"], [["a@b.com", "Al"]])
    with qtbot.waitSignal(controller.prepared, timeout=5000):
        controller.prepare_for_template("hubspot.contacts")
    controller.open_mapping_editor()
    # unmap the required Email column -> revalidation reports it missing
    with qtbot.waitSignal(controller.statusChanged, timeout=5000) as blocker:
        controller._mapping_view.set_source("Email", None)
    assert controller._mapping is not None
    assert controller._mapping.incoming_for("Email") is None
    assert "⚠️" in blocker.args[0] and "Email" in blocker.args[0]


def test_fix_all_normalizes_in_template_context(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:

    from tests.fakes.fake_dataset import FakeDataset

    monkeypatch.setattr(FixPreviewDialog, "exec", lambda self: QDialog.DialogCode.Accepted)
    controller, *_ = _make(qtbot, auto_validate=False, tmp_path=tmp_path)
    controller._dataset = FakeDataset(["Email", "First Name"], [["A@B.COM", "Al"]])
    from importdoctor.application.services.fix_service import FixService
    from importdoctor.infrastructure.registry import build_default_registry

    controller._fix_service = FixService(controller._dataset, build_default_registry())
    with qtbot.waitSignal(controller.prepared, timeout=5000):
        controller.prepare_for_template("hubspot.contacts")
    assert any(i.rule_id == "normalize.email" for i in controller._issues)  # suggested
    controller.fix_all()  # applies the registered normalize.email fixer
    qtbot.waitUntil(
        lambda: (
            controller._dataset is not None and controller._dataset.get(0, "Email") == "a@b.com"
        ),
        timeout=5000,
    )


def test_normalize_headers_applied_on_export(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from pathlib import Path

    from PySide6.QtWidgets import QMessageBox

    from importdoctor.application.services.export_service import ExportService
    from importdoctor.domain.models.export import ExportOptions
    from importdoctor.infrastructure.registry import build_default_registry
    from tests.fakes.fake_dataset import FakeDataset

    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: None)
    controller, *_ = _make(qtbot, auto_validate=False, tmp_path=tmp_path)
    controller._export = ExportService(build_default_registry())
    controller._dataset = FakeDataset(["first_name", "email_address"], [["Al", "a@b.com"]])

    with qtbot.waitSignal(controller.statusChanged, timeout=1000):
        controller.normalize_headers()
    out = tmp_path / "headers.csv"
    with qtbot.waitSignal(controller.exported, timeout=5000):
        controller.export(str(out), ExportOptions(format_id="csv", overwrite=True))
    header = Path(out).read_text(encoding="utf-8").splitlines()[0]
    assert "First Name" in header and "Email Address" in header
    assert "first_name" not in header


def test_open_mapping_without_template_is_guarded(qtbot: QtBot, tmp_path: Path) -> None:
    controller, *_ = _make(qtbot, auto_validate=False, tmp_path=tmp_path)
    with qtbot.waitSignal(controller.statusChanged, timeout=1000) as blocker:
        controller.open_mapping_editor()  # no template prepared yet
    assert "Prepare for a system" in blocker.args[0]


def test_export_applies_mapping_renames_headers(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from pathlib import Path

    from PySide6.QtWidgets import QMessageBox

    from importdoctor.application.services.export_service import ExportService
    from importdoctor.domain.models.export import ExportOptions
    from importdoctor.infrastructure.registry import build_default_registry
    from tests.fakes.fake_dataset import FakeDataset

    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: None)
    controller, *_ = _make(qtbot, auto_validate=False, tmp_path=tmp_path)
    controller._export = ExportService(build_default_registry())  # real writer for this test
    controller._dataset = FakeDataset(
        ["E-Mail Address", "First Name", "Junk"], [["a@b.com", "Al", "x"]]
    )
    with qtbot.waitSignal(controller.prepared, timeout=5000):
        controller.prepare_for_template("hubspot.contacts")

    out = tmp_path / "prepared.csv"
    with qtbot.waitSignal(controller.exported, timeout=5000):
        controller.export(str(out), ExportOptions(format_id="csv", overwrite=True))
    header = Path(out).read_text(encoding="utf-8").splitlines()[0]
    # exported with target names, mapped columns only, template order; original headers gone
    assert "Email" in header
    assert "First Name" in header
    assert "E-Mail Address" not in header  # source header renamed to the target field
    assert "Junk" not in header  # unmapped source column excluded


def test_prepare_unknown_template_is_graceful(qtbot: QtBot, tmp_path: Path) -> None:
    from tests.fakes.fake_dataset import FakeDataset

    controller, *_ = _make(qtbot, auto_validate=False, tmp_path=tmp_path)
    controller._dataset = FakeDataset(["a"], [["x"]])
    with qtbot.waitSignal(controller.statusChanged, timeout=1000) as blocker:
        controller.prepare_for_template("no.such.template")
    assert "Unknown template" in blocker.args[0]


def test_rule_manager_populated_on_start(qtbot: QtBot, tmp_path: Path) -> None:
    controller, *_ = _make(qtbot, auto_validate=False, tmp_path=tmp_path)
    rule_view = controller._rule_manager
    assert "whitespace.trim" in rule_view.enabled_ids()  # default-on rules start ticked
    assert rule_view._tree.topLevelItemCount() >= 3  # rules listed


def test_disabling_a_rule_persists_and_filters_validation(qtbot: QtBot, tmp_path: Path) -> None:
    controller, *_ = _make(qtbot, auto_validate=False, tmp_path=tmp_path)
    controller._rule_manager.set_rule_enabled("whitespace.trim", False)
    with qtbot.waitSignal(controller.statusChanged, timeout=2000) as blocker:
        controller.save_rule_settings()  # no dataset -> saves, does not validate
    assert "saved" in blocker.args[0].lower()
    # persisted to the rule-config service and excluded from the enabled set
    assert "whitespace.trim" not in controller._rule_config.enabled_rule_ids()


def test_reset_rule_settings_restores_defaults(qtbot: QtBot, tmp_path: Path) -> None:
    controller, *_ = _make(qtbot, auto_validate=False, tmp_path=tmp_path)
    controller._rule_manager.set_rule_enabled("whitespace.trim", False)
    controller.save_rule_settings()
    assert "whitespace.trim" not in controller._rule_config.enabled_rule_ids()
    controller.reset_rule_settings()
    assert "whitespace.trim" in controller._rule_config.enabled_rule_ids()
    assert "whitespace.trim" in controller._rule_manager.enabled_ids()


def test_required_columns_param_flows_into_validation(qtbot: QtBot, tmp_path: Path) -> None:
    # Configure required_columns via the Rule Manager, then a real validation flags the blank.
    from importdoctor.application.services.import_service import ImportService
    from importdoctor.application.services.validation_service import ValidationService
    from importdoctor.infrastructure.dataset.arrow_dataset import ArrowDatasetFactory
    from importdoctor.infrastructure.registry import build_default_registry

    controller, *_ = _make(qtbot, auto_validate=False, tmp_path=tmp_path)
    controller._rule_manager.set_param_value(
        "completeness.required_missing", "required_columns", ("email",)
    )
    controller.save_rule_settings()

    registry = build_default_registry()
    csv = tmp_path / "d.csv"
    # row 0 has a blank email but a non-blank row (so it isn't skipped as an empty line)
    csv.write_text("email,name\n,alice\nb@x.com,bob\n", encoding="utf-8")
    dataset = ImportService(registry, ArrowDatasetFactory()).open(str(csv)).dataset
    report = ValidationService(registry).validate(
        dataset,
        params_by_rule=controller._rule_config.params_by_rule(),
        enabled_rule_ids=controller._rule_config.enabled_rule_ids(),
    )
    assert any(i.rule_id == "completeness.required_missing" for i in report.issues)


def test_open_with_known_path_does_not_stop_for_import_options(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Drag-and-drop and recent files open straight away, using detected settings.

    Every field in the import-options dialog defaults to auto-detect, so making it mandatory
    put a click that changed nothing in front of every open.
    """
    from importdoctor.ui.dialogs import import_options_dialog

    shown: list[str] = []

    def record_and_cancel(self: import_options_dialog.ImportOptionsDialog) -> int:
        shown.append(self.path)
        return 0

    monkeypatch.setattr(import_options_dialog.ImportOptionsDialog, "exec", record_and_cancel)
    controller, *_ = _make(qtbot, auto_validate=False, tmp_path=tmp_path)
    source = tmp_path / "people.csv"
    source.write_text("name,email\nAda,a@b.com\n", encoding="utf-8")

    opened: list[str] = []
    monkeypatch.setattr(controller, "open", lambda path, options=None: opened.append(path))
    controller.prompt_open(str(source))

    assert opened == [str(source)]
    assert shown == []  # no dialog stood between the user and their data


def test_reopen_with_options_is_the_escape_hatch(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Detection can be wrong; File -> Reopen with import options... re-reads by hand."""
    from importdoctor.domain.models.session import ParseOptions
    from importdoctor.ui.dialogs import import_options_dialog

    monkeypatch.setattr(import_options_dialog.ImportOptionsDialog, "exec", lambda self: 1)
    monkeypatch.setattr(
        import_options_dialog.ImportOptionsDialog,
        "parse_options",
        lambda self: ParseOptions(encoding="cp1252", delimiter=";"),
    )
    controller, *_ = _make(qtbot, auto_validate=False, tmp_path=tmp_path)
    controller._source_path = str(tmp_path / "people.csv")

    reopened: list[tuple[str, ParseOptions | None]] = []
    monkeypatch.setattr(
        controller, "open", lambda path, options=None: reopened.append((path, options))
    )
    controller.reopen_with_options()

    assert len(reopened) == 1
    path, options = reopened[0]
    assert path == str(tmp_path / "people.csv")
    assert options is not None
    assert options.encoding == "cp1252" and options.delimiter == ";"


def test_export_over_existing_file_honours_the_save_dialog_answer(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Confirming 'Replace' in the save dialog must actually replace the file.

    The export options dialog used to re-ask via an unchecked 'Overwrite if the file exists'
    box, so a user who had just clicked Replace got 'Failed: <file> already exists.'
    """
    from PySide6.QtWidgets import QFileDialog, QMessageBox

    from importdoctor.application.services.export_service import ExportService
    from importdoctor.infrastructure.registry import build_default_registry
    from importdoctor.ui.dialogs import export_dialog
    from tests.fakes.fake_dataset import FakeDataset

    out = tmp_path / "clean.csv"
    out.write_text("stale,content\n1,2\n", encoding="utf-8")  # the save dialog said: replace it

    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: None)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(out), ""))
    monkeypatch.setattr(export_dialog.ExportDialog, "exec", lambda self: 1)

    controller, *_ = _make(qtbot, auto_validate=False, tmp_path=tmp_path)
    controller._export = ExportService(build_default_registry())
    controller._dataset = FakeDataset(["name"], [["Ada"]])

    with qtbot.waitSignal(controller.exported, timeout=5000):
        controller.prompt_export()

    assert "Ada" in out.read_text(encoding="utf-8")
    assert "stale" not in out.read_text(encoding="utf-8")


def test_export_asks_before_replacing_a_file_the_save_dialog_never_named(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Picking a format can move the destination; consent does not transfer to that file."""
    from PySide6.QtWidgets import QFileDialog, QMessageBox

    from importdoctor.domain.models.export import ExportOptions
    from importdoctor.ui.dialogs import export_dialog
    from tests.fakes.fake_dataset import FakeDataset

    typed = tmp_path / "clean.csv"  # what the save dialog asked about
    actual = tmp_path / "clean.json"  # where the chosen format sends it
    actual.write_text('[{"keep": "me"}]', encoding="utf-8")

    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: None)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(typed), ""))
    monkeypatch.setattr(export_dialog.ExportDialog, "exec", lambda self: 1)
    monkeypatch.setattr(
        export_dialog.ExportDialog,
        "export_options",
        lambda self: ExportOptions(format_id="json"),
    )
    asked: list[str] = []

    def record_and_decline(
        parent: QWidget | None, title: str, text: str, *a: object, **k: object
    ) -> QMessageBox.StandardButton:
        asked.append(text)
        return QMessageBox.StandardButton.No

    monkeypatch.setattr(QMessageBox, "question", record_and_decline)

    controller, *_ = _make(qtbot, auto_validate=False, tmp_path=tmp_path)
    controller._dataset = FakeDataset(["name"], [["Ada"]])
    controller.prompt_export()

    assert len(asked) == 1 and "clean.json" in asked[0]
    assert actual.read_text(encoding="utf-8") == '[{"keep": "me"}]'  # declined -> untouched


def test_changing_format_replaces_the_extension_rather_than_stacking_one() -> None:
    """Naming a file clean.csv then choosing Excel wrote clean.csv.xlsx."""
    from importdoctor.ui.app.workspace_controller import _with_extension

    assert _with_extension("/out/clean.csv", "xlsx") == str(Path("/out/clean.xlsx"))
    assert _with_extension("/out/clean.csv", "json") == str(Path("/out/clean.json"))
    assert _with_extension("/out/clean.csv", "csv") == "/out/clean.csv"
    # An extension we do not recognise is part of the name the user meant, so keep it.
    assert _with_extension("/out/export.2026-q1", "csv") == "/out/export.2026-q1.csv"


def test_readiness_banner_separates_mapping_problems_from_data_errors() -> None:
    """ "6 blocker(s)" appeared on a mapping screen whose every field showed "Mapped".

    blockers counts ERROR-severity issues in the data, so naming them "blockers" beside a
    mapping table reads as an accusation against the mapping.
    """
    from importdoctor.application.services.template_service import PreparationResult
    from importdoctor.domain.models.template import ReadinessSummary
    from importdoctor.ui.app.workspace_controller import _readiness_banner

    class _Template:
        display_name = "Workday — Workers"

    class _Prep:
        template = _Template()
        readiness = ReadinessSummary(
            total_required=3,
            mapped_required=3,
            missing_required=(),
            unmapped_source_columns=(),
            blockers=6,
            warnings=4,
        )

    banner = _readiness_banner(cast(PreparationResult, _Prep()))
    assert "data error(s) to fix" in banner
    assert "blocker" not in banner
    assert "unmapped required" not in banner  # nothing is unmapped, so do not imply otherwise


def test_readiness_banner_names_unmapped_required_fields() -> None:
    from importdoctor.application.services.template_service import PreparationResult
    from importdoctor.domain.models.template import ReadinessSummary
    from importdoctor.ui.app.workspace_controller import _readiness_banner

    class _Template:
        display_name = "Workday — Workers"

    class _Prep:
        template = _Template()
        readiness = ReadinessSummary(
            total_required=3,
            mapped_required=1,
            missing_required=("Employee ID", "Last Name"),
            unmapped_source_columns=(),
            blockers=0,
            warnings=0,
        )

    banner = _readiness_banner(cast(PreparationResult, _Prep()))
    assert "Employee ID" in banner and "Last Name" in banner
    assert "data error" not in banner  # there are none, so do not invent a count


def test_no_duplicates_message_says_what_was_compared(qtbot: QtBot, tmp_path: Path) -> None:
    """ "Found 0 duplicate row(s)" reads as "this data is clean".

    The scan compares every column, so two records for the same person differing only in an id
    are not duplicates to it -- which is how duplicates actually look in a CRM or HR export.
    """
    from tests.fakes.fake_dataset import FakeDataset

    controller, *_ = _make(qtbot, auto_validate=False, tmp_path=tmp_path)
    controller._dataset = FakeDataset(
        ["id", "name"], [["1", "Ada Lovelace"], ["2", "Ada Lovelace"]]
    )
    messages: list[str] = []
    controller.statusChanged.connect(messages.append)
    controller.detect_duplicates()
    qtbot.waitUntil(lambda: controller._dupe_report is not None, timeout=10000)
    message = messages[-1]
    assert "matched on every column" in message
    assert "compare fewer columns" in message  # and how to act on it
    assert "Found 0" not in message


def test_duplicates_can_be_matched_on_chosen_columns(qtbot: QtBot, tmp_path: Path) -> None:
    """The duplicate a CRM actually has: same person, different system id.

    Comparing every column finds nothing, which is why this had to become a choice.
    """
    from tests.fakes.fake_dataset import FakeDataset

    controller, *_ = _make(qtbot, auto_validate=False, tmp_path=tmp_path)
    controller._dataset = FakeDataset(
        ["account_id", "company", "contact_email"],
        [
            ["A1001", "Acme Corp", "john.smith@acme.com"],
            ["A1002", "Acme Corp.", "JOHN.SMITH@ACME.COM"],
            ["A1003", "Globex", "jane.doe@globex.io"],
        ],
    )

    controller.detect_duplicates()  # every column: the ids differ, so nothing matches
    qtbot.waitUntil(lambda: controller._dupe_report is not None, timeout=10000)
    assert _dupe_report(controller).stats.group_count == 0

    controller._dupe_report = None
    controller.detect_duplicates(["contact_email"])  # the key that actually identifies them
    qtbot.waitUntil(lambda: controller._dupe_report is not None, timeout=10000)
    # Case is normalised by the detector, so the two Acme rows are one group.
    assert _dupe_report(controller).stats.group_count == 1
    assert _dupe_report(controller).stats.duplicate_rows == 1


def test_duplicate_status_names_the_columns_it_matched_on(qtbot: QtBot, tmp_path: Path) -> None:
    from tests.fakes.fake_dataset import FakeDataset

    controller, *_ = _make(qtbot, auto_validate=False, tmp_path=tmp_path)
    controller._dataset = FakeDataset(["id", "email"], [["1", "a@b.com"], ["2", "c@d.com"]])
    messages: list[str] = []
    controller.statusChanged.connect(messages.append)

    controller.detect_duplicates(["email"])
    qtbot.waitUntil(lambda: controller._dupe_report is not None, timeout=10000)
    assert "matched on email" in messages[-1]

    controller._dupe_report = None
    controller.detect_duplicates()
    qtbot.waitUntil(lambda: controller._dupe_report is not None, timeout=10000)
    assert "matched on every column" in messages[-1]


def test_find_duplicates_without_a_file_is_guarded(qtbot: QtBot, tmp_path: Path) -> None:
    controller, *_ = _make(qtbot, auto_validate=False, tmp_path=tmp_path)
    with qtbot.waitSignal(controller.statusChanged, timeout=2000) as blocker:
        controller.prompt_find_duplicates()
    assert "Open a file" in blocker.args[0]


def test_reader_findings_reach_the_user(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """ParseResult.issues had no consumers at all.

    The parser built diagnostics for merged rows and skipped lines, and nothing ever read them,
    so silent data loss stayed silent through code written to prevent it.
    """
    from PySide6.QtWidgets import QMessageBox

    from importdoctor.domain.models.issue import Location, LocationScope

    warned: list[str] = []
    monkeypatch.setattr(
        QMessageBox, "warning", lambda parent, title, text, *a, **k: warned.append(text)
    )
    controller, *_ = _make(qtbot, auto_validate=False, tmp_path=tmp_path)

    parse_result = _fake_parse_result(3)
    reader_finding = Issue(
        "parser.csv.unterminated-quote",
        Severity.ERROR,
        "This file ends inside a quoted value.",
        Location(LocationScope.DATASET),
    )
    parse_result = dataclass_replace(parse_result, issues=[reader_finding])
    controller._on_parsed(parse_result)

    assert warned, "an ERROR from the reader must be put in front of the user"
    assert "quoted value" in warned[0]
    assert reader_finding in controller._parse_issues


def test_reader_findings_survive_revalidation(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A re-run of the rules must not quietly drop what the reader said about the file."""
    from PySide6.QtWidgets import QMessageBox

    from importdoctor.domain.models.issue import Location, LocationScope

    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: None)
    controller, *_ = _make(qtbot, auto_validate=False, tmp_path=tmp_path)
    reader_finding = Issue(
        "parser.csv.row-count-mismatch",
        Severity.ERROR,
        "Rows are missing.",
        Location(LocationScope.DATASET),
    )
    controller._on_parsed(dataclass_replace(_fake_parse_result(3), issues=[reader_finding]))

    controller.validate()
    qtbot.waitUntil(lambda: controller._validation_report is not None, timeout=10000)
    assert reader_finding in controller._issues
