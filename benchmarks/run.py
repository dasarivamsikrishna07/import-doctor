"""Benchmark runner + CI regression gate.

Runs a selected set of benchmarks over a small tier, builds a JSON-serializable report, and
(optionally) compares each metric to a committed baseline, returning a non-zero exit intent when
any guarded metric regresses beyond the performance-doc tolerances. See
``docs/07-quality/04-benchmark-framework.md``.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path

from benchmarks.bench_export import bench_export_csv
from benchmarks.bench_parse import bench_parse
from benchmarks.bench_validate import bench_validate
from benchmarks.harness import Comparison, Measurement, Tolerance, compare_to_baseline


def run_suite(
    workdir: str | Path, *, rows: int = 5_000, repeats: int = 3
) -> dict[str, Measurement]:
    """Run the parse/validate/export benchmarks at a small tier; return per-name measurements."""
    work = Path(workdir)
    work.mkdir(parents=True, exist_ok=True)
    return {
        "parse_csv": bench_parse("csv", rows, work, repeats=repeats),
        "parse_json": bench_parse("json", rows, work, repeats=repeats),
        "parse_xml": bench_parse("xml", rows, work, repeats=repeats),
        "validate_csv": bench_validate(rows, work, repeats=repeats),
        "export_csv": bench_export_csv(rows, work, repeats=repeats),
    }


def report(measurements: Mapping[str, Measurement]) -> dict[str, dict[str, float | int]]:
    """Convert measurements to a JSON-safe report dict."""
    return {name: m.to_dict() for name, m in measurements.items()}


def write_report(measurements: Mapping[str, Measurement], path: str | Path) -> Path:
    """Write the report as JSON to ``path`` and return it."""
    target = Path(path)
    target.write_text(json.dumps(report(measurements), indent=2), encoding="utf-8")
    return target


def gate(
    measurements: Mapping[str, Measurement],
    baselines: Mapping[str, Mapping[str, float | int]],
    tolerance: Tolerance | None = None,
) -> dict[str, Comparison]:
    """Compare each measurement to its baseline; return per-name comparisons.

    Names present in ``measurements`` but absent from ``baselines`` are skipped (no baseline yet).
    """
    out: dict[str, Comparison] = {}
    for name, measurement in measurements.items():
        baseline = baselines.get(name)
        if baseline is not None:
            out[name] = compare_to_baseline(measurement, baseline, tolerance)
    return out


def gate_ok(comparisons: Mapping[str, Comparison]) -> bool:
    """True if every compared metric is within tolerance (the CI gate result)."""
    return all(comparison.ok for comparison in comparisons.values())
