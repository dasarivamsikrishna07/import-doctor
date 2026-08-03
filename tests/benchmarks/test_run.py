"""End-to-end smoke test for the benchmark runner at a tiny row count."""

from __future__ import annotations

import json
from pathlib import Path

from benchmarks.harness import Measurement
from benchmarks.run import gate, gate_ok, report, run_suite, write_report


def test_run_suite_smoke(tmp_path: Path) -> None:
    results = run_suite(tmp_path, rows=200, repeats=2)
    assert set(results) == {"parse_csv", "parse_json", "parse_xml", "validate_csv", "export_csv"}
    assert all(isinstance(m, Measurement) for m in results.values())


def test_write_report_is_json(tmp_path: Path) -> None:
    results = run_suite(tmp_path, rows=200, repeats=2)
    out = write_report(results, tmp_path / "report.json")
    loaded = json.loads(out.read_text(encoding="utf-8"))
    assert set(loaded) == set(report(results))
    assert "median_s" in loaded["parse_csv"]


def test_gate_passes_against_generous_baseline(tmp_path: Path) -> None:
    results = run_suite(tmp_path, rows=200, repeats=2)
    generous = {name: {"median_s": 1000.0, "peak_bytes": 10**12} for name in results}
    comparisons = gate(results, generous)
    assert set(comparisons) == set(results)
    assert gate_ok(comparisons) is True


def test_gate_skips_unbaselined_metrics(tmp_path: Path) -> None:
    results = run_suite(tmp_path, rows=200, repeats=2)
    comparisons = gate(results, {"parse_csv": {"median_s": 1000.0, "peak_bytes": 10**12}})
    assert set(comparisons) == {"parse_csv"}


def test_gate_flags_regression(tmp_path: Path) -> None:
    results = run_suite(tmp_path, rows=200, repeats=2)
    strict = {name: {"median_s": 1e-9, "peak_bytes": 1} for name in results}
    comparisons = gate(results, strict)
    assert gate_ok(comparisons) is False
