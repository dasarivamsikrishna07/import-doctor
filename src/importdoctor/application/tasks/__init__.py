"""Framework-agnostic task helpers (cancellation, coordination)."""

from __future__ import annotations

from importdoctor.application.tasks.cancellation import (
    CooperativeCancellationToken,
    NullCancellationToken,
)

__all__ = ["CooperativeCancellationToken", "NullCancellationToken"]
