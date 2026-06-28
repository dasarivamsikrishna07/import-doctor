# Performance & Benchmarks

**Document:** 07-quality/02-performance-and-benchmarks.md
**Status:** Draft v1.0
**Last updated:** 2026-06-28
**Related:** [01-testing-strategy.md](01-testing-strategy.md), [03-ci-cd.md](03-ci-cd.md), [../02-architecture/05-concurrency-and-threading.md](../02-architecture/05-concurrency-and-threading.md), [../02-architecture/06-large-file-streaming.md](../02-architecture/06-large-file-streaming.md), [../03-engine/09-parsers.md](../03-engine/09-parsers.md), [../03-engine/01-rule-engine.md](../03-engine/01-rule-engine.md), [../01-requirements/02-non-functional-requirements.md](../01-requirements/02-non-functional-requirements.md)

## Purpose

This document defines Import Doctor's performance engineering: the concrete, testable targets, the benchmark suite that measures them, the datasets and metrics used, the profiling approach, the CI regression gate, the optimization levers available, and per-operation latency/throughput/memory budgets. Performance is a first-class product requirement — the app must open and validate a 1M-row / ~500MB file without freezing the UI and show first issues in under two seconds, all while keeping memory bounded through streaming.

## Table of Contents

1. [Performance principles](#1-performance-principles)
2. [Targets (SLOs)](#2-targets-slos)
3. [Per-operation budgets](#3-per-operation-budgets)
4. [Metrics & definitions](#4-metrics--definitions)
5. [Benchmark suite design](#5-benchmark-suite-design)
6. [Datasets](#6-datasets)
7. [Profiling approach](#7-profiling-approach)
8. [CI regression gating](#8-ci-regression-gating)
9. [Optimization levers](#9-optimization-levers)
10. [Reference hardware & reporting](#10-reference-hardware--reporting)
11. [Open questions / future](#11-open-questions--future)

---

## 1. Performance principles

1. **Stream, never slurp.** No operation loads an entire large file into memory; everything works in chunks (CSV/JSON/XML streaming, openpyxl read-only/write-only). See [../02-architecture/06-large-file-streaming.md](../02-architecture/06-large-file-streaming.md).
2. **UI never blocks.** All heavy work runs on `QThread` workers; the GUI thread stays responsive and renders results incrementally via batched signals. See [../02-architecture/05-concurrency-and-threading.md](../02-architecture/05-concurrency-and-threading.md).
3. **Columnar & vectorized.** The in-memory `Dataset` is Arrow-backed; column operations are vectorized rather than per-cell Python loops where possible.
4. **Bounded memory over peak speed.** Predictable, bounded memory is preferred to the fastest possible run that risks OOM on a user's machine.
5. **Measure, don't guess.** Every target has a benchmark; regressions are caught by CI, not by users.
6. **Determinism is preserved** under all optimizations (ADR-001) — chunking/parallelism must not change results.

---

## 2. Targets (SLOs)

Reference dataset: **1,000,000 rows ≈ 500 MB CSV**, ~20 columns of mixed types, on the [reference hardware](#10-reference-hardware--reporting).

| # | Target | Threshold |
|---|---|---|
| P1 | Open + validate 1M rows / ~500MB **without UI freeze** | GUI thread never blocked > **50 ms**; progress visible throughout |
| P2 | **First issues visible** after starting validation | **< 2 s** |
| P3 | **Bounded memory** during processing | Peak working set ≤ **~3× the active chunk set**, not ∝ file size; hard ceiling configurable (default target ≤ ~1.5 GB for the 500MB case) |
| P4 | End-to-end open→fully validated (1M rows) | **< 60 s** (goal < 45 s) |
| P5 | UI scroll/navigation on a 1M-row grid | **60 fps** target; frame budget ≤ **16 ms** via row-window virtualization |
| P6 | Cancellation latency | Work stops ≤ **1 chunk** (≤ ~250 ms) after cancel request |
| P7 | App cold start to interactive | **< 3 s** |
| P8 | Autosave/journal flush | Off the GUI thread; no perceptible hitch (< 50 ms main-thread impact) |

P1, P2, P3, P4 are **release-blocking**. Others are tracked and gated with tolerance.

---

## 3. Per-operation budgets

Budgets for the 1M-row / 500MB reference CSV, used to allocate the end-to-end P4 budget and to gate per-stage regressions. Throughput numbers are *minimum acceptable*; lower numbers fail the gate.

| Operation | Throughput (min) | Latency budget | Peak memory | Notes |
|---|---|---|---|---|
| **Parse** (CSV→Dataset) | ≥ 25 MB/s (≥ ~50k rows/s) | first chunk < 1 s | bounded by chunk + Arrow batch | pandas+pyarrow, chunked reader |
| **Validate** (all default rules) | ≥ 100k cells/s aggregate | **first issues < 2 s**; full < 40 s | issue buffer bounded, batched out | per-chunk rules stream; full-pass rules (duplicates) windowed |
| **Fix** (bulk "Fix All") | ≥ 50k fixes/s on staging | preview/affected-count < 1 s | staging delta only (not full copy) | one bulk op = one transaction |
| **Export** (Dataset→CSV) | ≥ 30 MB/s | first bytes < 1 s | streaming writer, bounded | UTF-8, formula-injection-safe |

Format multipliers (relative to CSV baseline, applied to parse budget): XLSX ~0.3–0.5× (openpyxl overhead), XLS slower (legacy), JSON via ijson ~0.5–0.7×, XML via lxml iterparse ~0.4–0.6×. Per-format baselines are stored separately in `benchmarks/baselines/`.

---

## 4. Metrics & definitions

| Metric | Definition | How measured |
|---|---|---|
| **Throughput** | rows/s and MB/s sustained over the run | total ÷ wall time, warm cache |
| **First-issue latency** | time from "validate" start to first `issuesBatch` reaching the UI model | instrumented signal timestamp |
| **End-to-end latency** | open→fully validated wall time | harness timer |
| **Peak memory** | max resident working set during the operation | `psutil` RSS sampling + `tracemalloc` for Python allocs |
| **Memory ratio** | peak ÷ file size | derived; must stay bounded (not linear in file size for streaming) |
| **GUI block time** | longest single main-thread stall | event-loop watchdog probe |
| **Frame time** | per-frame render cost while scrolling | Qt frame timing in UI perf test |
| **Cancellation latency** | cancel request → worker stopped | timestamp delta |
| **Cold start** | process launch → window interactive | harness / `QElapsedTimer` |

Each benchmark reports median plus p95 across N repeats to capture tail behavior, not just averages.

---

## 5. Benchmark suite design

Location: `benchmarks/` (see [../06-development/01-folder-structure.md §2](../06-development/01-folder-structure.md)). Built on **pytest-benchmark** for timing plus a custom memory sampler for RSS/`tracemalloc`.

```text
benchmarks/
├── conftest.py            # warmup/repeat config, memory-sampler fixture, dataset selection
├── datasets/              # deterministic generators + manifests (sizes, schemas, dirtiness)
├── bench_parse.py         # per format, per size
├── bench_validate.py      # rule set variants; first-issue + full timing
├── bench_fix.py           # single/bulk fix throughput; staging memory
├── bench_export.py        # per format streaming throughput
├── bench_ui.py            # @ui: grid scroll frame time, incremental issue fill (offscreen)
└── baselines/             # committed JSON baselines per metric/dataset/OS
```

Design rules:
- **Isolation:** each operation benchmarked independently *and* end-to-end, so regressions localize to a stage.
- **Warmup + repeats:** discard cold runs; report median + p95 over ≥ 5 repeats; pin process affinity where possible.
- **Memory captured alongside time** — a "faster but unbounded-memory" change must still fail P3.
- **Determinism check inside benchmark:** assert result hash matches expected so an optimization can't trade correctness for speed.
- **Parametrized over (format × size × rule-set)**; small sizes run in normal CI for smoke, full sizes run in the perf workflow.

---

## 6. Datasets

Generated deterministically (seeded) by `benchmarks/datasets/` — never committed (keeps repo small, runs reproducible).

| Tier | Rows | Approx size | Use |
|---|---|---|---|
| XS | 10k | ~5 MB | fast smoke in normal CI |
| S | 100k | ~50 MB | per-stage budgets in CI perf-lite |
| M | 1M | ~500 MB | **primary SLO target** (P1–P4) |
| L | 5M | ~2.5 GB | spill/memory-map stress, nightly only |

Each dataset has a **dirtiness profile** (whitespace, mixed casing, ambiguous dates, locale numbers, encoding artifacts, missing required values, exact + fuzzy duplicates) so validation/fix benchmarks reflect realistic workloads, not pristine data. Formats: CSV (baseline), XLSX, JSON/JSON Lines, XML — each with its own manifest and baseline.

---

## 7. Profiling approach

- **CPU:** `cProfile` + `pyinstrument` (statistical) for hot-path analysis; flamegraphs for parse/validate. `py-spy` for sampling a live/packaged process without code changes.
- **Memory:** `tracemalloc` snapshots for Python-object allocation, `psutil` RSS sampling for true peak, `memray` for deep allocation/leak investigation including native (pyarrow/lxml) allocations.
- **Line-level:** `line_profiler` on confirmed hot functions only.
- **Qt/UI:** event-loop watchdog (logs main-thread stalls > threshold), Qt frame timing, and verification that no heavy work runs on the GUI thread.
- **Workflow:** profile before optimizing; keep saved profiles/flamegraphs as artifacts on the perf workflow; never optimize without a measured hotspot.

---

## 8. CI regression gating

A dedicated workflow `.github/workflows/perf.yml` (see [03-ci-cd.md](03-ci-cd.md)) runs the benchmark suite and **gates merges/releases** on regressions.

- **Baselines:** committed under `benchmarks/baselines/<os>/<dataset>.json` (median, p95, peak memory) per metric and OS.
- **Comparison:** the workflow runs benchmarks, compares to baseline, and **fails if any guarded metric regresses beyond tolerance** — default **±10%** for throughput/latency, **+15%** for peak memory; SLO thresholds (P1–P4) are hard fails regardless of baseline.
- **Cadence:** S-tier perf-lite on every PR touching `infrastructure`/`application`/`domain` engine paths; full M/L tier nightly and on release tags.
- **Noise control:** dedicated/consistent runner class, warmup, median-of-N, and a small "flaky band" before failing; persistent regressions (two consecutive runs) escalate.
- **Updating baselines** is an explicit, reviewed PR change (with justification) — never automatic — so improvements lock in and regressions can't be normalized away.

---

## 9. Optimization levers

When a budget is at risk, apply (and measure) these levers in roughly this order:

| Lever | Where | Effect |
|---|---|---|
| **Chunked/streaming IO** | parsers/exporters | bounds memory; enables early first-issue (P2, P3) |
| **Arrow columnar storage** | `infrastructure/datasets/arrow_dataset.py` | compact memory, zero-copy slices, vectorizable |
| **Vectorization** | rules over columns | replace per-cell Python loops with pyarrow/pandas/numpy ops |
| **Execution planning** | rule engine | run per-chunk rules during streaming; defer only true full-pass rules (duplicates) |
| **Batched signal emission** | workers | coalesce issues into batches to cut Qt signal overhead and reflows |
| **Row-window virtualization** | `ui/widgets/data_grid.py` | render only visible rows → 60 fps on 1M rows (P5) |
| **Spill / memory-map** | `infrastructure/datasets/spill.py` | handle datasets larger than RAM (L tier) |
| **Lazy/columnar fix staging** | fix service | store only the delta, not a full dataset copy |
| **Cancellation tokens** | task manager | bound wasted work; check between chunks (P6) |
| **Lazy imports / startup trimming** | `main.py`, packaging | faster cold start (P7) |
| **String interning / dtype downcasting** | dataset build | reduce memory on high-cardinality/categorical columns |

Constraints: every optimization must preserve determinism and the inward dependency rule (no heavy libs leak into `domain`).

---

## 10. Reference hardware & reporting

- **Reference machine (for published SLOs):** 4-core / 8-thread x86-64, 16 GB RAM, SSD, Python 3.12. CI perf runners are pinned to a consistent class; cross-OS baselines (Windows/macOS/Linux) are kept separately because IO and binding overheads differ.
- **Reporting:** each perf run emits a JSON + human-readable summary artifact (throughput, p50/p95 latency, peak memory, GUI block time per operation and end-to-end), plus pass/fail vs. baseline and SLO. Release notes include a performance summary for the M-tier reference dataset.
- Numbers in this document are **engineering targets**; the committed baselines are the authoritative, machine-measured values the gate enforces.

---

## 11. Open questions / future

- Whether to parallelize chunk validation across worker processes/threads for additional throughput (must preserve determinism and bounded memory) — currently single worker-thread per task.
- Adaptive chunk sizing based on available RAM and column widths.
- A user-facing "performance mode" trade-off (more memory for more speed) on high-RAM machines.
- Continuous perf dashboard (trend charts) fed by the nightly perf workflow.
- GPU/native acceleration for fuzzy duplicate similarity at very large scale (out of scope for MVP).
