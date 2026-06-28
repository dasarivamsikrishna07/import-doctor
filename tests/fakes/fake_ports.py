"""Lightweight fakes for domain ports used in tests."""

from __future__ import annotations


class NeverCancel:
    """A :class:`CancellationToken` that is never cancelled."""

    def is_cancelled(self) -> bool:
        return False

    def cancel(self) -> None:  # pragma: no cover - trivial
        pass


class AlwaysCancel:
    """A :class:`CancellationToken` that is already cancelled."""

    def is_cancelled(self) -> bool:
        return True

    def cancel(self) -> None:  # pragma: no cover - trivial
        pass
