"""Deterministic performance tuning: adaptive chunk sizing and worker-count resolution.

Centralizes the optimization levers from ``docs/07-quality/02-performance-and-benchmarks.md`` §9
(chunk sizing, thread pools) as pure, testable functions sourced from :class:`Settings` + system
info. Deterministic (ADR-001): same inputs → same tuning. Thin-spec module (Module 34); see
``docs/07-quality/05-performance-optimizer.md``.
"""

from __future__ import annotations

from importdoctor.domain.ports import ConfigStore

_DEFAULT_AVG_ROW_BYTES = 128
_MIN_CHUNK_ROWS = 1_024
_MAX_CHUNK_ROWS = 262_144
_DEFAULT_WORKER_CAP = 4


def adaptive_chunk_rows(
    file_size_bytes: int,
    *,
    target_bytes: int,
    avg_row_bytes: int = _DEFAULT_AVG_ROW_BYTES,
    min_rows: int = _MIN_CHUNK_ROWS,
    max_rows: int = _MAX_CHUNK_ROWS,
) -> int:
    """Rows per chunk so a chunk is ~``target_bytes``, clamped to ``[min_rows, max_rows]``.

    Small files never use more rows than they contain's worth; huge files are capped so memory
    stays bounded (peak ∝ chunk, not file size — performance doc P3).

    Raises:
        ValueError: If ``avg_row_bytes`` or ``target_bytes`` is not positive.
    """
    if avg_row_bytes <= 0 or target_bytes <= 0:
        raise ValueError("avg_row_bytes and target_bytes must be positive")
    by_budget = max(1, target_bytes // avg_row_bytes)
    by_file = max(1, file_size_bytes // avg_row_bytes) if file_size_bytes > 0 else max_rows
    return max(min_rows, min(max_rows, by_budget, max(by_file, min_rows)))


def resolve_worker_count(cpu_count: int, configured_max: int | None = None) -> int:
    """Resolve the background worker pool size.

    Honors an explicit ``configured_max`` when positive; otherwise defaults to
    ``min(4, cpu_count)`` (performance doc §3), never below 1.
    """
    if configured_max is not None and configured_max > 0:
        return configured_max
    return max(1, min(_DEFAULT_WORKER_CAP, cpu_count))


class PerformanceTuner:
    """Resolves runtime tunables from the :class:`ConfigStore` and system characteristics."""

    def __init__(self, config: ConfigStore, *, cpu_count: int) -> None:
        self._config = config
        self._cpu_count = cpu_count

    def chunk_rows(self, file_size_bytes: int) -> int:
        """Adaptive chunk size using the configured chunk byte budget and row hint."""
        return adaptive_chunk_rows(
            file_size_bytes,
            target_bytes=self._config.get_int("performance/chunk_target_bytes", 16_777_216),
        )

    def worker_count(self) -> int:
        """The background worker pool size (configured or derived)."""
        configured = self._config.get_int("performance/max_workers", 0)
        return resolve_worker_count(self._cpu_count, configured or None)
