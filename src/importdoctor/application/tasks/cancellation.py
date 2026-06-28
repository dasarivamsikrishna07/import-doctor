"""Concrete cancellation tokens (Qt-free).

Implement the :class:`~importdoctor.domain.ports.CancellationToken` port. The cooperative
token is set from the UI thread and polled by workers between chunks; the null token is a
no-op default for synchronous calls. See
``docs/02-architecture/05-concurrency-and-threading.md``.
"""

from __future__ import annotations


class NullCancellationToken:
    """A token that is never cancelled (default for synchronous calls)."""

    def is_cancelled(self) -> bool:
        return False

    def cancel(self) -> None:
        pass


class CooperativeCancellationToken:
    """A simple settable cancellation flag, safe to set from another thread."""

    def __init__(self) -> None:
        self._cancelled = False

    def is_cancelled(self) -> bool:
        return self._cancelled

    def cancel(self) -> None:
        self._cancelled = True
