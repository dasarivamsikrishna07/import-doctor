"""Tests for the WorkspaceController wiring (open -> grid -> validate -> health -> export).

Uses fake services (no Arrow on a Qt thread) so the flow is deterministic; the real services are
covered by the synchronous application/infrastructure suites.
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtWidgets import QWidget

from importdoctor.domain.models.health import Band, HealthScore
from importdoctor.domain.models.issue import (
    Issue,
    Location,
    LocationScope,
    Severity,
)
from importdoctor.ui.app.workspace_controller import WorkspaceController
from importdoctor.ui.views.data_grid_view import DataGridView
from importdoctor.ui.views.validation_view import ValidationView
from importdoctor.ui.workers.task_manager import TaskManager

# --- fakes -----------------------------------------------------------------------------------


class _FakeDataset:
    def __init__(self, rows: int = 2) -> None:
        self._rows = rows

    @property
    def columns(self):
        from importdoctor.domain.models.column import ColumnSpec

        return (ColumnSpec(name="name", index=0),)

    def n_rows(self) -> int:
        return self._rows

    def get(self, row, col):
        return "x"


@dataclass
class _FakeParseResult:
    dataset: _FakeDataset


class _FakeImportService:
    def open(self, path, options=None, cancel=None, on_progress=None):
        if str(path).endswith(".bad"):
            from importdoctor.domain.errors import UnsupportedFormatError

            raise UnsupportedFormatError("nope")
        return _FakeParseResult(_FakeDataset(3))


@dataclass
class _FakeReport:
    issues: tuple
    rule_results: tuple = ()


class _FakeValidationService:
    def validate(self, dataset, cancel=None, on_batch=None, params_by_rule=None):
        issue = Issue("r", Severity.WARNING, "w", Location(LocationScope.CELL, 0, "name"))
        if on_batch is not None:
            on_batch([issue])
        return _FakeReport(issues=(issue,))


class _FakeHealthService:
    def compute(self, rule_results, evaluated_rows, computed_at, weights=None, total_issues=None):
        return HealthScore(
            overall=80.0,
            band=Band.FAIR,
            dimensions=(),
            total_rows=evaluated_rows,
            total_issues=total_issues or 0,
            computed_at=computed_at,
            config_hash="x",
        )


class _RecordingExportService:
    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def export(self, dataset, path, options, cancel=None, on_progress=None, changeset=None):
        self.calls.append((path, options.format_id))
        return None


def _make(qtbot, *, auto_validate=True):
    from importdoctor.infrastructure.registry import build_default_registry

    window = QWidget()
    qtbot.addWidget(window)
    grid = DataGridView(window)
    validation = ValidationView(window)
    nav: list[str] = []
    export = _RecordingExportService()
    controller = WorkspaceController(
        window=window,
        data_grid=grid,
        validation_view=validation,
        imports=_FakeImportService(),
        validation=_FakeValidationService(),
        health=_FakeHealthService(),
        export=export,
        registry=build_default_registry(),
        tasks=TaskManager(),
        navigate=nav.append,
        auto_validate=auto_validate,
    )
    return controller, grid, validation, nav, export


def test_open_populates_grid_and_navigates(qtbot) -> None:
    controller, grid, _validation, nav, _export = _make(qtbot, auto_validate=False)
    with qtbot.waitSignal(controller.statusChanged, timeout=3000):
        controller.open("/data/people.csv")
    qtbot.waitUntil(lambda: "data" in nav, timeout=3000)
    assert grid._model.rowCount() == 3  # dataset rendered


def test_open_auto_validates_and_updates_health(qtbot) -> None:
    controller, _grid, validation, nav, _export = _make(qtbot, auto_validate=True)
    # open -> auto-validate -> health computed and issues streamed.
    controller.open("/data/people.csv")
    qtbot.waitUntil(lambda: "validation" in nav, timeout=5000)
    qtbot.waitUntil(lambda: validation.explorer.visible_count() >= 1, timeout=5000)
    assert validation._health._score_label.text() == "80"


def test_open_failure_raises_error(qtbot) -> None:
    controller, _grid, _validation, _nav, _export = _make(qtbot, auto_validate=False)
    with qtbot.waitSignal(controller.errorRaised, timeout=3000) as blocker:
        controller.open("/data/thing.bad")
    assert "nope" in blocker.args[0]


def test_export_invokes_service(qtbot, monkeypatch) -> None:
    from PySide6.QtWidgets import QMessageBox

    from importdoctor.domain.models.export import ExportOptions

    # The success confirmation is modal; stub it so the test doesn't block.
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: None)

    controller, _grid, _validation, _nav, export = _make(qtbot, auto_validate=False)
    with qtbot.waitSignal(controller.statusChanged, timeout=3000):
        controller.open("/data/people.csv")
    qtbot.waitUntil(lambda: controller._dataset is not None, timeout=3000)
    with qtbot.waitSignal(controller.exported, timeout=3000) as blocker:
        controller.export("/out/clean.csv", ExportOptions(format_id="csv", overwrite=True))
    assert export.calls == [("/out/clean.csv", "csv")]
    assert blocker.args == ["/out/clean.csv"]


def test_validate_without_dataset_is_noop(qtbot) -> None:
    controller, _grid, _validation, nav, _export = _make(qtbot, auto_validate=False)
    controller.validate()  # no dataset loaded
    assert nav == []


def test_fix_all_cleans_dataset(qtbot, tmp_path) -> None:
    # Real registry + real FixService applying whitespace.trim to a real parsed dataset.
    from importdoctor.application.services.fix_service import FixService
    from importdoctor.application.services.import_service import ImportService
    from importdoctor.domain.models.issue import Location, LocationScope
    from importdoctor.infrastructure.dataset.arrow_dataset import ArrowDatasetFactory
    from importdoctor.infrastructure.registry import build_default_registry

    registry = build_default_registry()
    csv = tmp_path / "d.csv"
    csv.write_text('name\n"alice "\n', encoding="utf-8")  # trailing whitespace
    dataset = ImportService(registry, ArrowDatasetFactory()).open(str(csv)).dataset

    controller, _grid, _validation, _nav, _export = _make(qtbot, auto_validate=False)
    # Inject the parsed dataset + a real fix service + the whitespace issue (bypass worker open).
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

    assert dataset.get(0, "name") == "alice "  # before
    controller.fix_all()
    assert dataset.get(0, "name") == "alice"  # trimmed on the staging overlay


def test_fix_all_no_fixer_is_graceful(qtbot) -> None:
    controller, _grid, _validation, _nav, _export = _make(qtbot, auto_validate=False)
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
