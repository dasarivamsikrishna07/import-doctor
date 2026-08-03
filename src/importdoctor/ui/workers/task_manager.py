"""``TaskManager``: the single chokepoint for starting/owning background tasks.

A main-thread ``QObject`` that creates a ``QThread`` per task, moves the worker onto it, wires
the worker's signals to **its own slots** (so delivery is queued to the main thread), invokes the
caller's callbacks there, tears the thread down safely, and tracks live handles for cancellation
and a clean shutdown. Routing through bound-method slots is essential: connecting a signal to a
plain closure would use a DirectConnection on the worker thread, and tearing the thread down from
within itself aborts. See ``docs/02-architecture/05-concurrency-and-threading.md`` §5.
"""

from __future__ import annotations

import itertools
from collections.abc import Callable
from dataclasses import dataclass, field

from PySide6.QtCore import QObject, Qt, QThread, Signal, Slot

from importdoctor.ui.workers.worker import Worker

_ids = itertools.count(1)


@dataclass
class TaskHandle:
    """A live task's identity, wiring, and cancellation entry point."""

    id: str
    kind: str
    worker: Worker
    thread: QThread
    on_finished: Callable[[object], None] | None = None
    on_failed: Callable[[object], None] | None = None
    on_progress: Callable[[int], None] | None = None
    on_batch: Callable[[list[object]], None] | None = None
    on_message: Callable[[str], None] | None = None
    _cancelled: bool = field(default=False)

    def cancel(self) -> None:
        """Request cooperative cancellation (the worker stops at its next check)."""
        self._cancelled = True
        self.worker.token.cancel()

    @property
    def cancelled(self) -> bool:
        return self._cancelled


class TaskManager(QObject):
    """Owns the lifecycle of every background task."""

    taskStarted = Signal(str)
    taskFinished = Signal(str)
    taskFailed = Signal(str, object)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._tasks: dict[str, TaskHandle] = {}

    def submit(
        self,
        worker: Worker,
        *,
        kind: str,
        on_finished: Callable[[object], None] | None = None,
        on_failed: Callable[[object], None] | None = None,
        on_progress: Callable[[int], None] | None = None,
        on_batch: Callable[[list[object]], None] | None = None,
        on_message: Callable[[str], None] | None = None,
    ) -> TaskHandle:
        """Start ``worker`` on a fresh thread; return a :class:`TaskHandle`."""
        task_id = f"{kind}-{next(_ids)}"
        thread = QThread()
        worker.moveToThread(thread)
        handle = TaskHandle(
            id=task_id,
            kind=kind,
            worker=worker,
            thread=thread,
            on_finished=on_finished,
            on_failed=on_failed,
            on_progress=on_progress,
            on_batch=on_batch,
            on_message=on_message,
        )
        self._tasks[task_id] = handle

        # Connect to bound slots of THIS QObject (main-thread affinity) → queued delivery.
        worker.progress.connect(self._on_progress)
        worker.issuesBatch.connect(self._on_batch)
        worker.message.connect(self._on_message)
        worker.finished.connect(self._on_finished)
        worker.failed.connect(self._on_failed)
        # QueuedConnection posts run() into the worker thread's event loop *after* exec() starts.
        # A DirectConnection would run it during the `started` emission before exec() exists, so a
        # fast task could emit finished and trigger thread.quit() before the loop is running — the
        # quit would be lost and the thread (and wait()) would hang forever.
        thread.started.connect(worker.run, Qt.ConnectionType.QueuedConnection)
        thread.start()
        self.taskStarted.emit(task_id)
        return handle

    def cancel(self, task_id: str) -> None:
        """Request cancellation of one task, if still live."""
        handle = self._tasks.get(task_id)
        if handle is not None:
            handle.cancel()

    def cancel_all(self) -> None:
        """Request cancellation of every live task."""
        for handle in list(self._tasks.values()):
            handle.cancel()

    def active(self) -> list[TaskHandle]:
        """All currently live task handles."""
        return list(self._tasks.values())

    def shutdown(self, timeout_ms: int = 5000) -> None:
        """Cancel all tasks and wait for their threads to quit (called on app quit)."""
        self.cancel_all()
        for handle in list(self._tasks.values()):
            handle.thread.quit()
            handle.thread.wait(timeout_ms)
        self._tasks.clear()

    # --- worker signal slots (run on the main thread via queued connections) -----------------

    def _handle_for_sender(self) -> TaskHandle | None:
        sender = self.sender()
        for handle in self._tasks.values():
            if handle.worker is sender:
                return handle
        return None

    @Slot(int)
    def _on_progress(self, percent: int) -> None:
        handle = self._handle_for_sender()
        if handle is not None and handle.on_progress is not None:
            handle.on_progress(percent)

    @Slot(list)
    def _on_batch(self, batch: list[object]) -> None:
        handle = self._handle_for_sender()
        if handle is not None and handle.on_batch is not None:
            handle.on_batch(batch)

    @Slot(str)
    def _on_message(self, text: str) -> None:
        handle = self._handle_for_sender()
        if handle is not None and handle.on_message is not None:
            handle.on_message(text)

    @Slot(object)
    def _on_finished(self, result: object) -> None:
        handle = self._handle_for_sender()
        if handle is None:
            return
        if handle.on_finished is not None:
            handle.on_finished(result)
        self._teardown(handle.id)
        self.taskFinished.emit(handle.id)

    @Slot(object)
    def _on_failed(self, error: object) -> None:
        handle = self._handle_for_sender()
        if handle is None:
            return
        if handle.on_failed is not None:
            handle.on_failed(error)
        self._teardown(handle.id)
        self.taskFailed.emit(handle.id, error)

    def _teardown(self, task_id: str) -> None:
        handle = self._tasks.pop(task_id, None)
        if handle is None:
            return
        # Runs on the main thread (queued slot), so waiting on the worker thread is safe. We
        # avoid deleteLater() — a deferred delete could outlive the event loop and collide with
        # GC at interpreter shutdown (a PySide6 crash). A quit()+wait()'d thread is safe to drop.
        handle.thread.quit()
        handle.thread.wait()
