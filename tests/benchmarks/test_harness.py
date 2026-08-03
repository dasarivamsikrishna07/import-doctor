"""Tests for the benchmark measurement harness and regression gate."""

from __future__ import annotations

import pytest
from benchmarks.harness import (
    Measurement,
    Tolerance,
    compare_to_baseline,
    measure,
)


def test_measure_runs_repeats_and_captures_memory() -> None:
    calls = 0

    def fn() -> None:
        nonlocal calls
        calls += 1
        _ = [0] * 1000  # allocate so tracemalloc sees a nonzero peak

    result = measure(fn, repeats=3, warmup=1)
    assert calls == 4  # 1 warmup + 3 timed
    assert result.repeats == 3
    assert result.median_s >= 0.0
    assert result.p95_s >= result.median_s
    assert result.peak_bytes > 0


def test_measure_rejects_zero_repeats() -> None:
    with pytest.raises(ValueError, match="repeats must be"):
        measure(lambda: None, repeats=0)


def test_measurement_throughput_helpers() -> None:
    m = Measurement(median_s=2.0, p95_s=2.0, peak_bytes=0, repeats=1)
    assert m.throughput_mb_s(10_000_000) == pytest.approx(5.0)
    assert m.throughput_rows_s(1000) == pytest.approx(500.0)


def test_measurement_throughput_zero_time_is_inf() -> None:
    m = Measurement(median_s=0.0, p95_s=0.0, peak_bytes=0, repeats=1)
    assert m.throughput_mb_s(1) == float("inf")
    assert m.throughput_rows_s(1) == float("inf")


def test_compare_within_tolerance_passes() -> None:
    current = Measurement(median_s=1.05, p95_s=1.1, peak_bytes=1_100_000, repeats=3)
    baseline = {"median_s": 1.0, "peak_bytes": 1_000_000}
    result = compare_to_baseline(current, baseline)
    assert result.ok is True
    assert result.regressions == ()


def test_compare_detects_time_regression() -> None:
    current = Measurement(median_s=1.3, p95_s=1.4, peak_bytes=1_000_000, repeats=3)
    baseline = {"median_s": 1.0, "peak_bytes": 1_000_000}
    result = compare_to_baseline(current, baseline)
    assert result.ok is False
    assert any("time regressed" in r for r in result.regressions)


def test_compare_detects_memory_regression() -> None:
    current = Measurement(median_s=1.0, p95_s=1.0, peak_bytes=2_000_000, repeats=3)
    baseline = {"median_s": 1.0, "peak_bytes": 1_000_000}
    result = compare_to_baseline(current, baseline)
    assert result.ok is False
    assert any("memory regressed" in r for r in result.regressions)


def test_compare_custom_tolerance() -> None:
    current = Measurement(median_s=1.2, p95_s=1.2, peak_bytes=1_000_000, repeats=3)
    baseline = {"median_s": 1.0, "peak_bytes": 1_000_000}
    lenient = compare_to_baseline(current, baseline, Tolerance(time_pct=0.5))
    assert lenient.ok is True


def test_compare_zero_baseline_is_not_a_regression() -> None:
    current = Measurement(median_s=1.0, p95_s=1.0, peak_bytes=10, repeats=1)
    result = compare_to_baseline(current, {"median_s": 0.0, "peak_bytes": 0})
    assert result.ok is True
