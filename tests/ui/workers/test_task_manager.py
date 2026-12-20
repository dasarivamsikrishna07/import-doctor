"""pytest-qt tests for the Worker pattern and TaskManager lifecycle."""

from __future__ import annotations

from pytestqt.qtbot import QtBot

from importdoctor.application.tasks.cancellation import CooperativeCancellationToken
from importdoctor.domain.errors import ValidationError
from importdoctor.ui.workers.task_manager import TaskManager
from importdoctor.ui.workers.worker import CallableWorker, Worker


class _ResultWorker(Worker):
    def __init__(self, value: object) -> None:
        super().__init__()
        self._value = value

    def execute(self) -> object:
        return self._value


class _BoomWorker(Worker):
    def execute(self) -> object:
        raise ValidationError("bad data")


class _CancelWorker(Worker):
    """Loops until cancelled, then raises OperationCancelled via the token check."""

    def execute(self) -> object:
        from importdoctor.domain.errors import OperationCancelled

        for _ in range(1_000_000):
            if self._token.is_cancelled():
                raise OperationCancelled("stopped")
        return "not cancelled"


def test_worker_success_emits_finished(qtbot: QtBot) -> None:
    worker = _ResultWorker(42)
    with qtbot.waitSignal(worker.finished, timeout=2000) as blocker:
        worker.run()
    assert blocker.args == [42]


def test_worker_failure_emits_failed(qtbot: QtBot) -> None:
    worker = _BoomWorker()
    with qtbot.waitSignal(worker.failed, timeout=2000) as blocker:
        worker.run()
    assert isinstance(blocker.args[0], ValidationError)


def test_task_manager_runs_worker_to_finished(qtbot: QtBot) -> None:
    manager = TaskManager()
    results: list[object] = []
    with qtbot.waitSignal(manager.taskFinished, timeout=3000):
        manager.submit(
            _ResultWorker("done"),
            kind="parse",
            on_finished=results.append,
        )
    assert results == ["done"]
    assert manager.active() == []  # torn down after completion


def test_task_manager_reports_failure(qtbot: QtBot) -> None:
    manager = TaskManager()
    errors: list[object] = []
    with qtbot.waitSignal(manager.taskFailed, timeout=3000):
        manager.submit(_BoomWorker(), kind="validate", on_failed=errors.append)
    assert isinstance(errors[0], ValidationError)
    assert manager.active() == []


def test_task_manager_cancellation(qtbot: QtBot) -> None:
    manager = TaskManager()
    errors: list[object] = []
    handle = manager.submit(_CancelWorker(), kind="validate", on_failed=errors.append)
    assert handle.kind == "validate"
    with qtbot.waitSignal(manager.taskFailed, timeout=3000):
        manager.cancel(handle.id)
    from importdoctor.domain.errors import OperationCancelled

    assert isinstance(errors[0], OperationCancelled)
    assert handle.cancelled is True


def test_callable_worker_receives_token(qtbot: QtBot) -> None:
    seen: dict[str, object] = {}

    def work(*, cancel: object) -> str:
        seen["token"] = cancel
        return "ok"

    worker = CallableWorker(work, token=CooperativeCancellationToken())
    with qtbot.waitSignal(worker.finished, timeout=2000) as blocker:
        worker.run()
    assert blocker.args == ["ok"]
    assert isinstance(seen["token"], CooperativeCancellationToken)


def test_callable_worker_without_token_passing(qtbot: QtBot) -> None:
    worker = CallableWorker(lambda: "plain", pass_token=False)
    with qtbot.waitSignal(worker.finished, timeout=2000) as blocker:
        worker.run()
    assert blocker.args == ["plain"]


def test_progress_and_batch_signals_forwarded(qtbot: QtBot) -> None:
    manager = TaskManager()
    progress: list[int] = []
    batches: list[list[object]] = []

    class _StreamWorker(Worker):
        def execute(self) -> object:
            self.progress.emit(50)
            self.issuesBatch.emit([1, 2, 3])
            self.progress.emit(100)
            return "streamed"

    with qtbot.waitSignal(manager.taskFinished, timeout=3000):
        manager.submit(
            _StreamWorker(),
            kind="validate",
            on_progress=progress.append,
            on_batch=batches.append,
        )
    assert progress == [50, 100]
    assert batches == [[1, 2, 3]]


def test_shutdown_cancels_and_clears(qtbot: QtBot) -> None:
    manager = TaskManager()
    manager.submit(_ResultWorker(1), kind="parse")
    qtbot.wait(50)
    manager.shutdown()
    assert manager.active() == []
