# Benchmark Framework

**Document:** 07-quality/04-benchmark-framework.md
**Status:** Draft v1.0 (thin-spec, implemented Module 15)
**Last updated:** 2026-08-03
**Related:** [02-performance-and-benchmarks.md](02-performance-and-benchmarks.md), [03-ci-cd.md](03-ci-cd.md), [../06-development/01-folder-structure.md](../06-development/01-folder-structure.md)

## Purpose

This document specifies the concrete **tooling** that measures the targets defined in
[02-performance-and-benchmarks.md](02-performance-and-benchmarks.md): deterministic dataset
generators, a dependency-light measurement harness (wall time + peak memory), per-stage
benchmark functions (parse / validate / duplicate / export), a JSON report format, and a CI
regression gate. The performance doc owns the *targets and SLOs*; this doc owns *how they are
measured and gated*.

This is a **thin-spec** module: the performance doc set the targets but not the harness. Recorded
in [`../RECONCILIATIONS.md`](../RECONCILIATIONS.md) (entry 12).

## Design decisions

1. **Dependency-light core.** The harness uses only the stdlib (`time.perf_counter`,
   `tracemalloc`, `statistics`) so it runs anywhere without `pytest-benchmark`/`psutil` present.
   `pytest-benchmark` remains the CI runner of record; the native harness is what the benchmark
   functions and the regression gate are built on, keeping them unit-testable.
2. **Determinism baked in.** Generators are seeded (no RNG state leaks, no wall-clock); a
   benchmark asserts a result invariant (row count / value hash) so an "optimization" cannot
   trade correctness for speed (ADR-001).
3. **Time and memory together.** Every `Measurement` captures median/p95 wall time over N repeats
   **and** peak `tracemalloc` bytes, so a faster-but-unbounded-memory change still fails P3.
4. **Baselines are data, comparison is code.** Baselines live as JSON under
   `benchmarks/baselines/`; `compare_to_baseline` applies the tolerances from the performance doc
   §8 (±10% time, +15% memory) and returns a structured verdict the CI gate turns into a
   pass/fail. Updating a baseline is a deliberate, reviewed change — never automatic.

## Layout

```text
benchmarks/
├── __init__.py
├── harness.py            # Measurement, measure(), compare_to_baseline(), Tolerance
├── datasets/
│   ├── __init__.py
│   └── generator.py      # deterministic dirty-data generators (CSV/JSON/XML), size tiers
├── bench_parse.py        # parse throughput per format
├── bench_validate.py     # validate throughput + issue counts
├── bench_export.py       # export throughput per format
├── run.py                # run selected benchmarks -> report dict; regression gate
└── baselines/            # committed baseline JSON (per metric/dataset)
```

## Harness contract

- `measure(fn, *, repeats, warmup) -> Measurement` — runs `warmup` discarded iterations, then
  `repeats` timed iterations under `tracemalloc`; returns `Measurement(median_s, p95_s,
  peak_bytes, repeats)`.
- `Measurement.throughput_mb_s(size_bytes)` / `.throughput_rows_s(rows)` — derived rates.
- `Tolerance(time_pct=0.10, memory_pct=0.15)` — the performance-doc defaults.
- `compare_to_baseline(current, baseline, tolerance) -> Comparison` — per-metric
  `regressed: bool`, with the offending metric and delta; `Comparison.ok` is the gate result.

## Size tiers

`SizeTier` XS/S/M/L map to the row counts in the performance doc §6 (10k / 100k / 1M / 5M). CI
smoke uses XS; perf-lite uses S; M/L run in the dedicated perf workflow only. Generated datasets
are never committed (they are reproducible from the seed).

## Dirtiness profile

The generator injects the realistic-workload artifacts named in the performance doc §6
(leading/trailing whitespace, mixed casing, empty required values, and exact duplicate rows) so
validate/fix/duplicate benchmarks reflect real work, not pristine data. The profile is
deterministic given the seed.

## Out of scope (deferred)

UI frame-time benchmarks (`bench_ui.py`), the `psutil` RSS sampler, `memray`/`pyinstrument`
profiling integration, and the `.github/workflows/perf.yml` runner are deferred to the UI phase
and delivery hardening (Module 34), consistent with the performance doc. The regression-gate
*logic* is implemented and unit-tested now; wiring it to a committed baseline per-OS in CI lands
with the CI module.
