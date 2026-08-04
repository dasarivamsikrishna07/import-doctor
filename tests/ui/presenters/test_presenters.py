"""Presenter tests: verify wiring (submit → worker thread → signals) with fake services.

The presenters' job is *wiring*, not parsing/validation — those services are covered exhaustively
by the synchronous application/infrastructure suites. Using fakes here keeps the tests
deterministic and avoids running the Arrow-backed engine on a Qt worker thread (a known pyarrow
+ QThread interaction under headless WSL; see RECONCILIATIONS #15). Pure-Python work on the same
TaskManager threading path is exercised in tests/ui/workers.
"""

from __future__ import annotations

from dataclasses import dataclass

from importdoctor.domain.models.issue import (
    Issue,
    Location,
    LocationScope,
    Severity,
)
from importdoctor.ui.presenters.import_presenter import ImportPresenter
from importdoctor.ui.presenters.validation_presenter import ValidationPresenter
from importdoctor.ui.workers.task_manager import TaskManager


@dataclass
class _FakeParseResult:
    rows: int


class _FakeImportService:
    def open(self, path, options=None, cancel=None, on_progress=None):
        if path.endswith(".bad"):
            from importdoctor.domain.errors import UnsupportedFormatError

            raise UnsupportedFormatError("nope")
        if on_progress is not None:
            on_progress(100)
        return _FakeParseResult(rows=2)


@dataclass
class _FakeReport:
    issues: tuple


class _FakeValidationService:
    def validate(
        self, dataset, cancel=None, on_batch=None, params_by_rule=None, enabled_rule_ids=None
    ):
        issue = Issue("r", Severity.WARNING, "w", Location(LocationScope.CELL, 0, "name"))
        if on_batch is not None:
            on_batch([issue])
        return _FakeReport(issues=(issue,))


def test_import_presenter_emits_parsed(qtbot) -> None:
    presenter = ImportPresenter(_FakeImportService(), TaskManager())
    with qtbot.waitSignal(presenter.parsed, timeout=3000) as blocker:
        presenter.open("/data/people.csv")
    assert blocker.args[0].rows == 2


def test_import_presenter_emits_failed(qtbot) -> None:
    presenter = ImportPresenter(_FakeImportService(), TaskManager())
    with qtbot.waitSignal(presenter.failed, timeout=3000) as blocker:
        presenter.open("/data/thing.bad")
    assert blocker.args[0] is not None


def test_validation_presenter_streams_and_finishes(qtbot) -> None:
    presenter = ValidationPresenter(_FakeValidationService(), TaskManager())
    batches: list[list] = []
    presenter.issuesBatch.connect(batches.append)
    with qtbot.waitSignal(presenter.finished, timeout=3000) as blocker:
        presenter.validate(dataset=object())
    report = blocker.args[0]
    assert len(report.issues) == 1
    assert sum(len(b) for b in batches) == 1
