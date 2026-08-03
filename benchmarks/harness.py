"""Dependency-light measurement harness: wall time + peak memory, and baseline comparison.

Uses only the stdlib so it runs without ``pytest-benchmark``/``psutil``. Every measurement
captures median/p95 wall time over N repeats *and* peak ``tracemalloc`` bytes, so a
faster-but-unbounded-memory change still fails the memory tolerance. See
``docs/07-quality/04-benchmark-framework.md``.
"""

from __future__ import annotations

import statistics
import time
import tracemalloc
from collections.abc import Callable, Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class Measurement:
    """The timing + memory result of running a callable ``repeats`` times.

    Attributes:
        median_s: Median wall-clock seconds across the timed repeats.
        p95_s: 95th-percentile wall-clock seconds (tail behavior).
        peak_bytes: Peak Python allocation (``tracemalloc``) during a single timed run.
        repeats: Number of timed iterations (excludes warmup).
    """

    median_s: float
    p95_s: float
    peak_bytes: int
    repeats: int

    def throughput_mb_s(self, size_bytes: int) -> float:
        """Throughput in MB/s given the input size, using the median time."""
        if self.median_s <= 0:
            return float("inf")
        return (size_bytes / 1_000_000) / self.median_s

    def throughput_rows_s(self, rows: int) -> float:
        """Throughput in rows/s given the input row count, using the median time."""
        if self.median_s <= 0:
            return float("inf")
        return rows / self.median_s

    def to_dict(self) -> dict[str, float | int]:
        """Serialize to a JSON-safe dict (baseline format)."""
        return {
            "median_s": self.median_s,
            "p95_s": self.p95_s,
            "peak_bytes": self.peak_bytes,
            "repeats": self.repeats,
        }


def _percentile(values: list[float], pct: float) -> float:
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    rank = pct * (len(ordered) - 1)
    low = int(rank)
    high = min(low + 1, len(ordered) - 1)
    frac = rank - low
    return ordered[low] + (ordered[high] - ordered[low]) * frac


def measure(fn: Callable[[], object], *, repeats: int = 5, warmup: int = 1) -> Measurement:
    """Run ``fn`` ``warmup`` (discarded) + ``repeats`` (timed) times; return a :class:`Measurement`.

    Peak memory is captured with ``tracemalloc`` around the first timed run.

    Raises:
        ValueError: If ``repeats`` < 1.
    """
    if repeats < 1:
        raise ValueError("repeats must be >= 1")
    for _ in range(warmup):
        fn()
    times: list[float] = []
    peak_bytes = 0
    for i in range(repeats):
        if i == 0:
            tracemalloc.start()
            start = time.perf_counter()
            fn()
            elapsed = time.perf_counter() - start
            _, peak_bytes = tracemalloc.get_traced_memory()
            tracemalloc.stop()
        else:
            start = time.perf_counter()
            fn()
            elapsed = time.perf_counter() - start
        times.append(elapsed)
    return Measurement(
        median_s=statistics.median(times),
        p95_s=_percentile(times, 0.95),
        peak_bytes=peak_bytes,
        repeats=repeats,
    )


@dataclass(frozen=True)
class Tolerance:
    """Regression tolerances (performance doc §8 defaults)."""

    time_pct: float = 0.10
    memory_pct: float = 0.15


@dataclass(frozen=True)
class Comparison:
    """The verdict of comparing a current measurement to a baseline.

    Attributes:
        ok: True if neither time nor memory regressed beyond tolerance.
        time_delta_pct: Fractional change in median time (positive = slower).
        memory_delta_pct: Fractional change in peak memory (positive = more memory).
        regressions: Human-readable descriptions of each breached metric.
    """

    ok: bool
    time_delta_pct: float
    memory_delta_pct: float
    regressions: tuple[str, ...]


def compare_to_baseline(
    current: Measurement,
    baseline: Mapping[str, float | int],
    tolerance: Tolerance | None = None,
) -> Comparison:
    """Compare ``current`` against a baseline dict; report time/memory regressions.

    Raises:
        KeyError: If the baseline is missing ``median_s`` or ``peak_bytes``.
    """
    tol = tolerance or Tolerance()
    base_time = float(baseline["median_s"])
    base_mem = float(baseline["peak_bytes"])
    time_delta = (current.median_s - base_time) / base_time if base_time else 0.0
    mem_delta = (current.peak_bytes - base_mem) / base_mem if base_mem else 0.0
    regressions: list[str] = []
    if time_delta > tol.time_pct:
        regressions.append(
            f"time regressed {time_delta:+.1%} (> {tol.time_pct:.0%} tolerance)",
        )
    if mem_delta > tol.memory_pct:
        regressions.append(
            f"peak memory regressed {mem_delta:+.1%} (> {tol.memory_pct:.0%} tolerance)",
        )
    return Comparison(
        ok=not regressions,
        time_delta_pct=time_delta,
        memory_delta_pct=mem_delta,
        regressions=tuple(regressions),
    )
