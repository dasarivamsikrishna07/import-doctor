"""Tests for the performance tuner (adaptive chunk sizing, worker counts)."""

from __future__ import annotations

from pathlib import Path

import pytest

from importdoctor.application.performance.tuning import (
    PerformanceTuner,
    adaptive_chunk_rows,
    resolve_worker_count,
)
from importdoctor.infrastructure.persistence.config_store import FileConfigStore


def test_adaptive_chunk_rows_budget_bound() -> None:
    # target 1 MiB / 128 bytes ~= 8192 rows, within clamps, and file is large.
    rows = adaptive_chunk_rows(10**9, target_bytes=1_048_576, avg_row_bytes=128)
    assert rows == 8192


def test_adaptive_chunk_rows_clamps_min() -> None:
    rows = adaptive_chunk_rows(10**9, target_bytes=1024, avg_row_bytes=128, min_rows=1024)
    assert rows == 1024  # tiny budget clamped up to the floor


def test_adaptive_chunk_rows_clamps_max() -> None:
    rows = adaptive_chunk_rows(10**12, target_bytes=10**9, avg_row_bytes=1, max_rows=262_144)
    assert rows == 262_144  # huge budget clamped down to the ceiling


def test_adaptive_chunk_rows_small_file() -> None:
    rows = adaptive_chunk_rows(500, target_bytes=1_048_576, avg_row_bytes=128, min_rows=1024)
    # A 500-byte file needs far fewer rows than the budget; floor applies.
    assert rows == 1024


def test_adaptive_chunk_rows_validates() -> None:
    with pytest.raises(ValueError, match="must be positive"):
        adaptive_chunk_rows(1000, target_bytes=0)
    with pytest.raises(ValueError, match="must be positive"):
        adaptive_chunk_rows(1000, target_bytes=1000, avg_row_bytes=0)


def test_resolve_worker_count() -> None:
    assert resolve_worker_count(8) == 4  # default cap
    assert resolve_worker_count(2) == 2
    assert resolve_worker_count(0) == 1  # never below 1
    assert resolve_worker_count(8, configured_max=6) == 6
    assert resolve_worker_count(8, configured_max=0) == 4  # 0 -> derive


def test_tuner_reads_config(tmp_path: Path) -> None:
    config = FileConfigStore(tmp_path / "config.json")
    config.set("performance/chunk_target_bytes", 262144)  # 256 KiB
    config.set("performance/max_workers", 3)
    tuner = PerformanceTuner(config, cpu_count=16)
    assert tuner.chunk_rows(10**9) == 2048  # 262144 / 128
    assert tuner.worker_count() == 3


def test_tuner_derives_worker_count_when_unset(tmp_path: Path) -> None:
    config = FileConfigStore(tmp_path / "config.json")
    tuner = PerformanceTuner(config, cpu_count=2)
    assert tuner.worker_count() == 2
