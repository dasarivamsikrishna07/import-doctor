"""The ``Worker(QObject)`` pattern: heavy work off the UI thread via ``moveToThread``.

A worker owns a :class:`CancellationToken`, runs ``execute()`` on its thread, and emits exactly
one terminal signal (``finished`` XOR ``failed``). It MUST NOT touch any ``QWidget``. Typed
domain errors and cancellation are surfaced as ``failed`` payloads. See
``docs/02-architecture/05-concurrency-and-threading.md`` §3/§4.
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QObject, Signal, Slot

from importdoctor.application.tasks.cancellation import CooperativeCancellationToken
from importdoctor.domain.errors import ImportDoctorError, OperationCancelled
from importdoctor.domain.ports import CancellationToken


class Worker(QObject):
    """Base for all background work. Subclasses implement :meth:`execute`.

    Signals (all emitted from the worker thread; Qt delivers them queued to the UI thread):
        progress: 0..100 percent, monotonic, coalescible.
        issuesBatch: an incremental batch (``list``) of results.
        message: an optional human-readable status line.
        finished: terminal success; payload is the result (0 or 1, last signal).
        failed: terminal error; payload is the exception (0 or 1, last signal).
    """

    progress = Signal(int)
    issuesBatch = Signal(list)
    message = Signal(str)
    finished = Signal(object)
    failed = Signal(object)

    def __init__(self, token: CancellationToken | None = None) -> None:
        super().__init__()
        self._token: CancellationToken = token or CooperativeCancellationToken()

    @property
    def token(self) -> CancellationToken:
        return self._token

    @Slot()
    def run(self) -> None:
        """Run :meth:`execute`, emitting exactly one terminal signal."""
        try:
            result = self.execute()
        except OperationCancelled as exc:
            self.failed.emit(exc)  # cancellation is a clean terminal state
        except ImportDoctorError as exc:
            self.failed.emit(exc)  # typed domain error -> UI dialog
        except Exception as exc:
            self.failed.emit(exc)
        else:
            self.finished.emit(result)

    def execute(self) -> object:
        """Perform the heavy work and return the result. Implemented by subclasses."""
        raise NotImplementedError


class CallableWorker(Worker):
    """A worker that runs an arbitrary callable receiving the worker's cancellation token.

    Convenience for wrapping an application-service call without a bespoke subclass. The callable
    may use ``worker.progress.emit`` / ``worker.issuesBatch.emit`` via the passed helpers.
    """

    def __init__(
        self,
        fn: Callable[..., object],
        *,
        token: CancellationToken | None = None,
        pass_token: bool = True,
    ) -> None:
        super().__init__(token)
        self._fn = fn
        self._pass_token = pass_token

    def execute(self) -> object:
        if self._pass_token:
            return self._fn(cancel=self._token)
        return self._fn()
