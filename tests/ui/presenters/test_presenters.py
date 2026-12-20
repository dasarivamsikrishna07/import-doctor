"""Presenter tests: verify wiring (submit → worker thread → signals) with fake services.

The presenters' job is *wiring*, not parsing/validation — those services are covered exhaustively
by the synchronous application/infrastructure suites. Using fakes here keeps the tests
deterministic and avoids running the Arrow-backed engine on a Qt worker thread (a known pyarrow
+ QThread interaction under headless WSL; see RECONCILIATIONS #15). Pure-Python work on the same
TaskManager threading path is exercised in tests/ui/workers.
"""

from __future__ import annotations

from collections.abc import Collection

from pytestqt.qtbot import QtBot

from importdoctor.application.engine.rule_engine import (
    BatchCallback,
    ParamsByRule,
    ValidationReport,
)
from importdoctor.application.services.import_service import ImportService
from importdoctor.application.services.validation_service import ValidationService
from importdoctor.domain.models.dataset import Dataset
from importdoctor.domain.models.issue import (
    Issue,
    Location,
    LocationScope,
    Severity,
)
from importdoctor.domain.models.parsing import ParseResult, ParseStats
from importdoctor.domain.models.session import ParseOptions
from importdoctor.domain.ports import CancellationToken, ProgressFn
from importdoctor.ui.presenters.import_presenter import ImportPresenter
from importdoctor.ui.presenters.validation_presenter import ValidationPresenter
from importdoctor.ui.workers.task_manager import TaskManager
from tests.fakes.fake_dataset import FakeDataset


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
        if path.endswith(".bad"):
            from importdoctor.domain.errors import UnsupportedFormatError

            raise UnsupportedFormatError("nope")
        if on_progress is not None:
            on_progress(100)
        return ParseResult(
            dataset=FakeDataset(["name"], [["a"], ["b"]]),
            effective_options=ParseOptions(format_id="csv"),
            stats=ParseStats(
                rows_emitted=2, rows_skipped=0, columns=1, bytes_read=0, encoding_used="utf-8"
            ),
        )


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


def test_import_presenter_emits_parsed(qtbot: QtBot) -> None:
    presenter = ImportPresenter(_FakeImportService(), TaskManager())
    with qtbot.waitSignal(presenter.parsed, timeout=3000) as blocker:
        presenter.open("/data/people.csv")
    assert blocker.args[0].stats.rows_emitted == 2


def test_import_presenter_emits_failed(qtbot: QtBot) -> None:
    presenter = ImportPresenter(_FakeImportService(), TaskManager())
    with qtbot.waitSignal(presenter.failed, timeout=3000) as blocker:
        presenter.open("/data/thing.bad")
    assert blocker.args[0] is not None


def test_validation_presenter_streams_and_finishes(qtbot: QtBot) -> None:
    presenter = ValidationPresenter(_FakeValidationService(), TaskManager())
    batches: list[list[Issue]] = []
    presenter.issuesBatch.connect(batches.append)
    with qtbot.waitSignal(presenter.finished, timeout=3000) as blocker:
        presenter.validate(dataset=FakeDataset(["name"], []))
    report = blocker.args[0]
    assert len(report.issues) == 1
    assert sum(len(b) for b in batches) == 1
