# Performance Optimizer

**Document:** 07-quality/05-performance-optimizer.md
**Status:** Draft v1.0 (thin-spec, implemented Module 34)
**Last updated:** 2026-08-03
**Related:** [02-performance-and-benchmarks.md](02-performance-and-benchmarks.md), [04-benchmark-framework.md](04-benchmark-framework.md), [../RECONCILIATIONS.md](../RECONCILIATIONS.md)

## Purpose

Centralizes the tunable optimization levers from
[02-performance-and-benchmarks.md](02-performance-and-benchmarks.md) §9 into deterministic,
testable helpers (`application/performance/tuning.py`) that services and the composition root use
to size chunks and the worker pool. Most levers (streaming, Arrow storage, per-chunk rules, atomic
writes) are already implemented in Phases 1–3; this module makes the *sizing* decisions explicit
and configurable. Thin-spec module — recorded in [`../RECONCILIATIONS.md`](../RECONCILIATIONS.md)
(#16).

## Levers implemented here

- `adaptive_chunk_rows(file_size_bytes, *, target_bytes, avg_row_bytes, min_rows, max_rows)` —
  rows per chunk so a chunk is roughly `target_bytes`, clamped so peak memory is bounded by the
  chunk (not the file — performance doc P3) and small files don't over-allocate.
- `resolve_worker_count(cpu_count, configured_max)` — the background pool size, honoring an
  explicit config or defaulting to `min(4, cpu)` (never below 1).
- `PerformanceTuner(config, cpu_count)` — reads `performance/chunk_target_bytes` and
  `performance/max_workers` from the `ConfigStore` and applies the helpers.

## Method

Optimize against measured budgets, not guesses: the benchmark harness (Module 15) provides
before/after numbers, and the regression gate keeps improvements from silently regressing. All
tuning is deterministic (same inputs → same sizing; ADR-001) and never changes results, only
how work is scheduled.

## Out of scope (future)

Spill-to-disk / memory-map for larger-than-RAM datasets, rule scheduling reordering, and adaptive
runtime feedback (resizing chunks mid-run from observed throughput) are deferred; the helpers are
the seam where they would attach.
