# Large-File Streaming and Memory Management

**Document:** 02-architecture/06-large-file-streaming.md
**Status:** Draft v1.0
**Last updated:** 2026-06-28
**Related:** [05-concurrency-and-threading.md](05-concurrency-and-threading.md), [02-domain-model.md](02-domain-model.md), [../03-engine/09-parsers.md](../03-engine/09-parsers.md), [../03-engine/01-rule-engine.md](../03-engine/01-rule-engine.md), [../03-engine/10-export-engine.md](../03-engine/10-export-engine.md), [../07-quality/02-performance-and-benchmarks.md](../07-quality/02-performance-and-benchmarks.md)

## Purpose
Import Doctor must open and validate ~1M rows / ~500 MB without freezing the UI or exhausting
memory. This document specifies the streaming and chunking strategy, the Arrow-backed columnar
in-memory `Dataset`, memory-mapping and spill for very large files, chunk-size tuning, the rule
engine's per-chunk vs full-pass execution contract, UI row virtualization, and per-format
streaming behavior, all under a bounded-memory guarantee.

## Table of Contents
1. [Principles](#1-principles)
2. [The Dataset abstraction](#2-the-dataset-abstraction)
3. [Arrow-backed columnar storage](#3-arrow-backed-columnar-storage)
4. [Chunking model](#4-chunking-model)
5. [Memory-mapping and spill](#5-memory-mapping-and-spill)
6. [Per-chunk vs full-pass rules](#6-per-chunk-vs-full-pass-rules)
7. [UI row virtualization](#7-ui-row-virtualization)
8. [Per-format streaming](#8-per-format-streaming)
9. [Bounded-memory budget](#9-bounded-memory-budget)
10. [End-to-end data flow](#10-end-to-end-data-flow)
11. [Edge cases and failure modes](#11-edge-cases-and-failure-modes)
12. [Targets and benchmarks](#12-targets-and-benchmarks)
13. [Open questions / Future](#13-open-questions--future)

---

## 1. Principles

1. **Never load a whole large file just to inspect it.** Parse incrementally; surface the first
   rows and first issues fast.
2. **Columnar, not row-of-dicts.** Tabular data lives column-major (Apache Arrow) for compact
   storage, zero-copy slicing, and vectorized rule evaluation.
3. **Bounded memory.** Resident memory is a function of chunk size and the staging delta, not file
   size. Beyond a threshold, data spills to disk and is memory-mapped.
4. **Streaming everywhere** — parse, validate, fix-apply, and export all operate chunk-at-a-time.
5. **The core is store-agnostic.** `domain/` sees only the `Dataset` Protocol; whether it is fully
   in-RAM, memory-mapped, or spilled is an infrastructure concern.

---

## 2. The Dataset abstraction

`Dataset` is a `Protocol` in `domain/` (no pyarrow import in the signature — pyarrow types are
referenced only in the infrastructure implementation). It is the single tabular interface the
entire engine programs against.

```python
# domain/dataset.py  (illustrative Protocol)
from typing import Protocol, Iterator, Iterable, Any

class Column(Protocol):
    name: str
    logical_type: "LogicalType"      # domain type enum (STRING/INT/FLOAT/BOOL/DATE/...)

class Dataset(Protocol):
    @property
    def columns(self) -> list[Column]: ...
    def n_rows(self) -> int: ...                      # may be exact or best-known during parse
    def get(self, row: int, col: int) -> Any: ...     # random access (may page from spill)
    def set(self, row: int, col: int, value: Any) -> None: ...  # writes to STAGING, not source
    def iter_column(self, col: int) -> Iterator[Any]: ...
    def chunks(self, size: int) -> Iterator["DatasetChunk"]: ...  # primary streaming entry point
    def slice(self, start: int, length: int) -> "DatasetChunk": ...  # for UI windows
```

`DatasetChunk` is itself a small `Dataset` view over a contiguous row range, backed by a
zero-copy Arrow slice where possible.

**Source immutability.** `set()` never writes to the source file. It records into the staging
layer (see [../03-engine/06-fix-engine.md](../03-engine/06-fix-engine.md)); `get()` overlays
staged values on top of the immutable base. This is central to the privacy/safety guarantee in
[11-security-and-privacy.md](11-security-and-privacy.md).

---

## 3. Arrow-backed columnar storage

The in-memory `Dataset` is implemented in `infrastructure/dataset/arrow_dataset.py` over
`pyarrow.Table` / `RecordBatch`:

- **Column-major.** Each column is an Arrow `ChunkedArray`; the table is a list of `RecordBatch`es,
  each batch corresponding naturally to one streaming chunk.
- **Dictionary encoding** for low-cardinality string columns (categoricals like country codes,
  status flags) cuts memory dramatically for typical accountant/HR data.
- **Zero-copy slicing.** UI windows and chunk iteration produce slices without copying buffers.
- **Null bitmaps** represent missing values precisely (distinguishing empty-string from null) —
  important for Completeness rules in the health score.
- **Vectorized compute.** Many column- and cell-level rules use `pyarrow.compute` kernels
  (regex match, range compare, null count) which run in C and release the GIL — see
  [05-concurrency-and-threading.md](05-concurrency-and-threading.md).
- **Interop.** pandas is used only as a transient convenience for some CSV reads (pandas with the
  pyarrow backend); the canonical store is Arrow. We avoid keeping a pandas `DataFrame` resident.

The staging layer is a sparse overlay: `dict[(row, col) -> value]` for scattered edits, promoted
to a replacement column when an edit touches a large fraction of a column (e.g. bulk fix of an
entire column), to keep overlay lookups cheap.

---

## 4. Chunking model

The chunk is the universal unit of streaming, progress, and cancellation.

- **Default chunk size:** 64 Ki rows (`DATASET_CHUNK_ROWS = 65_536`), configurable.
- **Adaptive sizing:** the parser may shrink the chunk for very wide tables (many columns) to keep
  each `RecordBatch` near a target byte size (`DATASET_CHUNK_TARGET_BYTES`, default 16 MiB), and
  grow it for narrow tables. The effective rule is `rows = clamp(target_bytes / est_row_bytes,
  4Ki, 256Ki)`.
- **Alignment.** Validation chunks align to Arrow `RecordBatch` boundaries so iteration is
  zero-copy.
- **Progress granularity.** One progress tick per chunk gives ~16 updates for a 1M-row file at 64Ki
  — coalesced by the UI (see threading doc §7).

| Tuning knob | Default | Effect |
|---|---|---|
| `DATASET_CHUNK_ROWS` | 65 536 | Rows per chunk/batch |
| `DATASET_CHUNK_TARGET_BYTES` | 16 MiB | Adaptive byte budget per chunk |
| `ISSUE_BATCH_SIZE` | 500 | Issues per UI batch (threading doc) |
| `SPILL_THRESHOLD_BYTES` | 512 MiB | Resident table size triggering spill |
| `UI_WINDOW_ROWS` | ~3× viewport | Rows materialized for the grid |

---

## 5. Memory-mapping and spill

Most files (≤ ~500 MB after columnar/dictionary compression often far less resident) fit in RAM.
For files exceeding the budget, two mechanisms keep memory bounded:

**Memory-mapping (read path).** Where the source can be represented as Arrow IPC/Feather, the
`Dataset` opens it with `pyarrow.memory_map` so the OS page cache, not the heap, holds the bulk;
random `get()`/window reads page in on demand.

**Spill (large parse).** During parsing, completed `RecordBatch`es are appended to an on-disk
**Arrow IPC stream** file in the spill directory (under the OS temp / user-cache dir — see §9 and
[10-configuration.md](10-configuration.md)). When resident batches exceed `SPILL_THRESHOLD_BYTES`,
older batches are evicted from RAM and served via memory-map. The `Dataset` keeps a hot window of
recent/active batches plus an LRU of mapped batches.

```
parse stream ─▶ RecordBatch ─▶ [hot RAM window]  ──evict──▶  spill.arrow (mmap)
                                     │                              ▲
                                 chunks()/slice() reads ───────────┘ (page in on demand)
```

Spill files are:
- created with `temp + rename` atomicity per segment,
- deleted on document close and on clean exit,
- never the source file (source stays untouched),
- excluded from backups and clearly located in a cache dir (not user documents).

---

## 6. Per-chunk vs full-pass rules

The rule engine plans execution based on each rule's **scope**, declared by the rule (see
[../03-engine/01-rule-engine.md](../03-engine/01-rule-engine.md)).

| Rule scope | Streamable? | Execution |
|---|---|---|
| Cell-level (e.g. invalid email) | Yes | Per chunk; emit issues immediately |
| Column-level stateless (e.g. type check) | Yes | Per chunk |
| Column-level aggregate (e.g. % null for Completeness) | Streaming accumulate | Per chunk accumulate → finalize after last chunk |
| Row-level (cross-field within a row) | Yes | Per chunk |
| Cross-row (duplicates) | No (needs all rows) | Two-pass: pass 1 build keys/index (streamed), pass 2 emit groups |
| Dataset-level (schema-wide, totals) | Partial | Streamed accumulators finalized at end |

**Execution plan.** The engine partitions rules into:
1. **Streaming rules** — run inside `for chunk in dataset.chunks()`; issues stream out via
   `issuesBatch` (threading doc §7).
2. **Accumulating rules** — maintain bounded state across chunks (counters, running hashes,
   bloom/blocking structures) and finalize once after the last chunk; finalization issues stream
   in a final batch.
3. **Full-pass rules** — declared as needing a complete pass; the engine either reuses the single
   chunk iteration (most accumulate fine) or schedules a dedicated second streamed pass
   (duplicate detection, which builds a key index in pass 1, then emits groups).

Crucially, duplicate detection does **not** load all rows as objects: it streams chunks, building
a compact key→row-id index (and, for fuzzy, normalized blocking keys), so memory stays bounded by
the index size, not the data size. See
[../03-engine/03-duplicate-detection.md](../03-engine/03-duplicate-detection.md).

---

## 7. UI row virtualization

The data grid never instantiates a widget per cell or a row object per row. It is a
`QAbstractTableModel` over the `Dataset` with **row-window virtualization**:

- `rowCount()` returns `dataset.n_rows()`; `columnCount()` returns `len(dataset.columns)`.
- `data(index, role)` calls `dataset.get(row, col)` (overlaying staging) — cheap, paged.
- Only the rows in/near the viewport are materialized. A **prefetch window** of
  `UI_WINDOW_ROWS` (~3× the visible rows) is fetched ahead via `dataset.slice()` on scroll,
  off-thread for spilled data when a fetch would page from disk (small `TaskManager` micro-task)
  so scrolling never blocks.
- `QTableView` with uniform row heights and `setUniformRowHeights`-equivalent behavior keeps
  layout O(viewport).
- Issue highlighting and diff coloring are computed per visible cell on demand from an interval
  index of issues keyed by (row, col), not by scanning all issues.

This means a 1M-row file shows instantly after parse; memory for the grid is O(viewport), not
O(rows).

---

## 8. Per-format streaming

All parsers implement the `Parser` port and stream into the Arrow `Dataset`. Format details are
confined to `infrastructure/parsers/` (see [../03-engine/09-parsers.md](../03-engine/09-parsers.md)
and [../09-adr/ADR-004-parsing-libraries.md](../09-adr/ADR-004-parsing-libraries.md)).

| Format | Library | Streaming mechanism | Notes |
|---|---|---|---|
| CSV / TSV | pandas (pyarrow engine) / pyarrow CSV | `read_csv` with chunked reader; or `pyarrow.csv.open_csv` block reader | Charset via `charset-normalizer` (sampled prefix); dialect/delimiter sniffing on a sampled prefix; type inference per column with override |
| XLSX | `openpyxl` read-only mode | `iter_rows()` row stream → batched into RecordBatches | Read-only mode avoids loading the whole workbook DOM; shared strings handled incrementally |
| XLS (legacy) | `xlrd` | Sheet read; XLS files are inherently small (64K-row limit) so full read is acceptable | Bounded by the format's own size cap |
| JSON | `ijson` | Iterative parse of `item` events over a top-level array; never materializes the whole array | Supports JSON Lines (one object per line, streamed line-by-line) |
| XML | `lxml.etree.iterparse` | Event-based; `element.clear()` after each record to free the parsed subtree | XXE protection mandatory — external entities disabled (see security doc) |

Common pipeline: detect/sample → produce typed columns → accumulate into RecordBatches of
`DATASET_CHUNK_ROWS` → append to the `Dataset` (RAM or spill) → emit `progress`. Row count for
streamed formats is "best known so far" until the stream ends, then exact; the UI shows an
approximate count with a "+" until finalized.

---

## 9. Bounded-memory budget

Resident memory target while a 500 MB / 1M-row CSV is open and validated:

```
resident ≈ hot_window(batches)            # ~ SPILL_THRESHOLD or less
         + staging_overlay                # ~ proportional to edits, not file
         + issue_store                     # frozen Issue dataclasses, bounded by issue count
         + ui_window                       # O(viewport)
         + library/runtime overhead
```

- The **hot window** is capped by `SPILL_THRESHOLD_BYTES`; beyond it, data is on disk/mmapped.
- The **issue store** is the one structure that scales with detected problems; it is kept as a
  columnar/compact structure (interned messages, integer rule ids, packed locations) and is the
  reason for `ISSUE_UI_HIGHWATER` backpressure (threading doc §7). For pathological inputs (every
  cell invalid), issues are capped per rule with a "N more…" rollup to protect memory.
- Spill / cache directory: OS user-cache dir (e.g. `%LOCALAPPDATA%\ImportDoctor\cache`,
  `~/Library/Caches/ImportDoctor`, `~/.cache/ImportDoctor`), overridable via config and never the
  user's documents folder.

---

## 10. End-to-end data flow

```
File (source, immutable)
   │  Parser port (infra)  ── stream chunks ──▶  Arrow Dataset (RAM + spill/mmap)
   │                                                 │
   │                                   chunks(size)  │  slice(start,len)
   ▼                                                 ▼
ValidationService ──per-chunk rules──▶ Issues   IssueTableModel / DataGridModel (virtualized)
   │   accumulate full-pass rules │                  ▲
   │   finalize ──────────────────┘                  │ get(row,col) overlays staging
   ▼                                                 │
HealthScore + RuleResult                       FixService staging overlay (edits, never source)
                                                     │
                                               Export engine ── stream ──▶ new output file (atomic)
```

---

## 11. Edge cases and failure modes

| Scenario | Handling |
|---|---|
| File larger than RAM | Spill + mmap keeps resident bounded; parse continues. |
| Spill dir out of disk space | `DiskSpillError` raised → surfaced as actionable dialog ("Free up space or change cache location"); partial dataset discarded. |
| Extremely wide table (10k columns) | Adaptive chunk shrinks rows/chunk; UI horizontally virtualizes columns too. |
| Single gigantic cell (huge text blob) | Cell value capped for display with "view full" affordance; stored as-is in Arrow. |
| Ragged CSV rows | Parser pads/truncates per dialect policy and emits a structural `Issue`; does not abort. |
| Malformed mid-stream (truncated JSON/XML) | Parser emits parsed rows so far, raises `ParseError` for the remainder, UI offers partial-open. |
| n_rows requested before stream ends | Returns best-known count; finalized at end. |
| Scroll to row 999,999 in spilled data | Window fetch pages from mmap off-thread; brief placeholder cells, no freeze. |

---

## 12. Targets and benchmarks

Authoritative targets and the benchmark harness live in
[../07-quality/02-performance-and-benchmarks.md](../07-quality/02-performance-and-benchmarks.md).
Summary targets this design must satisfy:

- Open + validate 1M rows / ~500 MB CSV with **no UI freeze** (no main-thread stall > 1 frame).
- **First issues visible < 2 s** after opening (streamed batches).
- **Bounded memory**: resident stays within the configured budget via spill.
- Smooth scroll over a 1M-row virtualized grid (60 fps target, fetches off-thread).

These are tracked in CI as regression benchmarks with fixed synthetic datasets.

---

## 13. Open questions / Future

- **Arrow Dataset / Acero** streaming query engine for push-down filters on spilled data.
- **mmap of source-format-native indexes** (e.g. Parquet) when users import Parquet (future format).
- **Column pruning**: don't materialize columns the active profile/schema never references.
- **Compression of spill** (LZ4 frame) to trade CPU for disk I/O on huge files.
- **Shared spill across documents** with reference counting for multi-document sessions.
