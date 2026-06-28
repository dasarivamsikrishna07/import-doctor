# Diff Engine

**Document:** 03-engine/08-diff-engine.md
**Status:** Draft v1.0
**Last updated:** 2026-06-28
**Related:** ../03-engine/06-fix-engine.md, ../03-engine/07-undo-redo.md, ../03-engine/10-export-engine.md, ../02-architecture/03-application-services.md, ../02-architecture/06-large-file-streaming.md, ../05-ui-ux/06-diff-viewer-ui.md

## Purpose

The Diff Engine computes a **structured `Changeset`** — not a text diff — describing exactly
how the staged/fixed `Dataset` differs from the original. It produces cell-, value-, and
row-level change records grouped by the fix/transaction that caused them, feeds the side-by-side
Diff Viewer, scales to large changesets, and can export a human-readable change-log.

---

## Table of Contents

1. [Why structured, not textual](#1-why-structured-not-textual)
2. [Change records: cell / value / row](#2-change-records-cell--value--row)
3. [The `Changeset` data model](#3-the-changeset-data-model)
4. [`DiffService` signature](#4-diffservice-signature)
5. [How the diff is computed](#5-how-the-diff-is-computed)
6. [Grouping by fix / transaction](#6-grouping-by-fix--transaction)
7. [How the Diff Viewer consumes it](#7-how-the-diff-viewer-consumes-it)
8. [Performance for large changesets](#8-performance-for-large-changesets)
9. [Change-log export](#9-change-log-export)
10. [Edge cases](#10-edge-cases)
11. [Open questions / Future](#11-open-questions--future)

---

## 1. Why structured, not textual

A text diff (line-based) is wrong for tabular data: reordering, type-aware values, and
cell-granular highlighting all need structure. The Diff Engine instead emits typed records
keyed by `(row, column)` so the UI can:

- highlight the exact changed cell (not a whole line),
- color-code by `FixKind` (../03-engine/06-fix-engine.md),
- show before/after **typed** values (a number vs string matters),
- group changes by the transaction that produced them (../03-engine/07-undo-redo.md),
- and stay correct under sorting/filtering in the grid.

The Diff Engine lives in the **application layer** (`application/diff_service.py`) and depends
only on domain types and the `Dataset` Protocol.

---

## 2. Change records: cell / value / row

| Level | Record | When |
|-------|--------|------|
| **Cell** | `CellChange(location, old_value, new_value, kind, rule_id, txn_id)` | A single cell's value changed (the common case for fixes). |
| **Value** | the `old_value`/`new_value` pair *inside* a `CellChange`, type-aware | Rendering/formatting of the before/after pair (e.g. `"01/02/2026"` → `"2026-01-02"`). |
| **Row** | `RowChange(row, change_type, cells, rule_id, txn_id)` | Whole-row add/drop, or a row containing ≥1 cell change. |

```python
class ChangeType(enum.Enum):
    MODIFIED = "modified"     # cell value changed
    ADDED    = "added"        # row inserted (rare; e.g. split)
    REMOVED  = "removed"      # row dropped (e.g. drop-invalid, dedupe)
```

`RowChange` aggregates the `CellChange`s for that row so the viewer can render a row in one pass
and the change-log can summarize per row.

---

## 3. The `Changeset` data model

```python
# domain/diff.py

@dataclass(frozen=True)
class CellChange:
    location: CellLocation          # (row, column)
    old_value: object | None
    new_value: object | None
    kind: FixKind                   # drives color-coding in the viewer
    rule_id: str | None             # provenance (None = manual edit)
    txn_id: str                     # transaction/command that produced it

@dataclass(frozen=True)
class RowChange:
    row: int
    change_type: ChangeType
    cells: tuple[CellChange, ...]   # empty for pure ADDED/REMOVED
    rule_id: str | None
    txn_id: str

@dataclass(frozen=True)
class ChangeGroup:
    """All changes produced by ONE fix/transaction (see undo-redo transactions)."""
    txn_id: str
    label: str                      # e.g. "Normalize dates (ISO)"
    rule_id: str | None
    kind: FixKind
    cell_changes: int
    row_changes: int

@dataclass(frozen=True)
class Changeset:
    rows: tuple[RowChange, ...]               # ordered by row index
    groups: tuple[ChangeGroup, ...]           # ordered by application time
    index: ChangeIndex                        # fast lookup (see §8)
    summary: ChangeSummary                    # counts by kind / dimension / column

@dataclass(frozen=True)
class ChangeSummary:
    total_cells: int
    total_rows_affected: int
    rows_added: int
    rows_removed: int
    by_kind: dict[FixKind, int]
    by_column: dict[str, int]
```

`ChangeIndex` provides O(1) lookups used by the virtualized grid:

```python
class ChangeIndex(Protocol):
    def cell(self, row: int, column: str) -> CellChange | None: ...
    def row(self, row: int) -> RowChange | None: ...
    def by_txn(self, txn_id: str) -> Sequence[CellChange]: ...
    def changed_rows(self) -> Sequence[int]: ...   # sorted, for "next change" nav
```

---

## 4. `DiffService` signature

```python
# application/diff_service.py

class DiffService:
    def __init__(self, bus: SignalBus): ...

    def compute(self, base: Dataset, staged: StagingDataset) -> Changeset:
        """Full structured diff between the original base and the staged/fixed view."""

    def apply_delta(self, changeset: Changeset, command: Command,
                    direction: Literal["apply", "revert"]) -> Changeset:
        """Incrementally update the Changeset for one commit/undo/redo
        without recomputing the whole thing (see §8)."""

    def for_preview(self, base: Dataset, staged: StagingDataset,
                    pending: Sequence[Fix]) -> Changeset:
        """Changeset for an uncommitted preview (drives the confirm dialog)."""

    def export_changelog(self, changeset: Changeset, fmt: ChangelogFormat,
                         out: BinaryIO) -> None:
        """Stream a human-readable change-log (CSV/JSON/Markdown)."""
```

`compute`/`apply_delta` are pure functions over the `Dataset` Protocol — no Qt, no I/O — and so
are golden-file testable (../07-quality/01-testing-strategy.md).

---

## 5. How the diff is computed

The staging overlay (../03-engine/06-fix-engine.md §5) already knows precisely which cells
changed, so the diff is **not** a full table scan in the common path:

```
StagingDataset
 ├─ overlay: {(row,col): new_value}      # changed cells
 └─ dropped_rows: {row, ...}

DiffService.compute(base, staged):
  for (loc, new) in staged.overlay.items():
      old = base.get(loc.row, loc.column)
      if old != new:                       # type-aware comparison
          emit CellChange(loc, old, new, kind, rule_id, txn_id)
  for r in staged.dropped_rows:
      emit RowChange(r, REMOVED, ...)
  group CellChanges by txn_id  -> ChangeGroup[]
  bucket RowChanges by row     -> rows[]
  build ChangeIndex + ChangeSummary
```

- **Provenance** (`rule_id`, `txn_id`, `kind`) is carried on each `CellEdit` from the
  `FixCommand` (../03-engine/07-undo-redo.md), so the diff knows *which fix* caused each change
  without re-running rules.
- **Type-aware equality**: comparison normalizes numeric/temporal types so `1` vs `1.0` or
  `2026-01-02` (date) vs string are compared by value, with formatting captured for display.
- Because the overlay is sparse, `compute` is O(#changes), not O(#cells).

---

## 6. Grouping by fix / transaction

Every change carries `txn_id`, the id of the `FixCommand`/`Transaction` that produced it. The
`Changeset.groups` list mirrors the undo history one-to-one:

```
ChangeGroup[0]  txn=t1  "Trim whitespace"          cells=1204  rows=1180
ChangeGroup[1]  txn=t2  "Normalize dates (ISO)"     cells= 980  rows= 980
ChangeGroup[2]  txn=t3  "Fill missing Country=US"    cells=  42  rows=  42
```

This lets the Diff Viewer and Action History panel (../03-engine/07-undo-redo.md §7) filter the
diff to a single transaction ("show only what 'Normalize dates' changed"), and lets undo/redo
update the changeset by adding/removing exactly one group via `apply_delta`.

---

## 7. How the Diff Viewer consumes it

Full UI spec: **../05-ui-ux/06-diff-viewer-ui.md**. Contract from the engine side:

- The viewer renders a **side-by-side before/after grid** with **synced scrolling**. For each
  visible cell it calls `ChangeIndex.cell(row, column)`; a hit drives highlight + color
  (by `FixKind`) and the before/after value pair.
- `ChangeIndex.changed_rows()` powers "next/previous change" navigation (F-key shortcuts,
  ../05-ui-ux/04-keyboard-shortcuts.md) without scanning the whole grid.
- Row-level `ADDED`/`REMOVED` render as inserted/struck rows.
- A group/transaction selector filters via `ChangeIndex.by_txn(txn_id)`.
- The viewer is read-only and **virtualized**: it pulls only the changes for the visible row
  window from the index, matching the grid's row-window virtualization
  (../02-architecture/06-large-file-streaming.md).
- The same `Changeset` (from `for_preview`) backs the **preview/confirm** dialog before an
  Apply (../03-engine/06-fix-engine.md §7), so preview and post-commit diff are identical.

```
   ORIGINAL                         FIXED
 ┌───┬──────────────┐            ┌───┬──────────────┐
 │ 12│ Hire Date    │            │ 12│ Hire Date    │
 │   │ 01/02/2026 ●─┼─ MODIFIED ─┼─► │ 2026-01-02 ● │   (● = REFORMAT color)
 │ 13│ Email        │            │ 13│ Email        │
 │   │  bob@x.com   │  REMOVED   │ ──┼── (row dropped, deduplicate)
 └───┴──────────────┘            └───┴──────────────┘
        ▲ synced scroll ▲           ▲ synced scroll ▲
```

---

## 8. Performance for large changesets

| Concern | Strategy |
|---------|----------|
| **Build cost** | Driven by the sparse overlay ⇒ O(#changes), independent of dataset size. |
| **Incremental updates** | `apply_delta` adds/removes a single transaction's records on commit/undo/redo instead of recomputing the whole `Changeset`. |
| **Lookup cost** | `ChangeIndex` is a hash map keyed by `(row, column)` for O(1) cell hits during scrolling; `changed_rows()` kept sorted for binary-search navigation. |
| **Memory** | Same value-interning/dictionary-encoding as `FixCommand` edits (../03-engine/07-undo-redo.md §10): a million identical fills share one stored value. |
| **Huge changesets** | Records can spill to the journal-backed store; the in-memory index keeps row keys, lazily loading before/after payloads for the visible window only. |
| **UI throughput** | Viewer queries only visible rows; "next change" jumps via the sorted row list, never a full scan. |
| **Threading** | `compute`/`export_changelog` run on a `QThread` worker for very large sets, streaming progress (../02-architecture/05-concurrency-and-threading.md); the UI stays responsive. |

Bounded-memory guarantee: the changeset's footprint scales with the **number of changes**, not
the size of the dataset — consistent with the streaming/large-file strategy.

---

## 9. Change-log export

A user-facing audit artifact summarizing every applied fix (also offered as an optional add-on
to data export, ../03-engine/10-export-engine.md):

```python
class ChangelogFormat(enum.Enum):
    CSV = "csv"; JSON = "json"; MARKDOWN = "markdown"
```

- **CSV/JSON**: one record per `CellChange` — `txn_id, label, rule_id, kind, row, column,
  old_value, new_value, timestamp`. Streamed, so a million-row change-log never loads fully
  into memory.
- **Markdown**: a readable report grouped by `ChangeGroup` with per-group counts and a header
  summary (`ChangeSummary`): totals by kind, by column, rows added/removed, and the health-score
  delta (../03-engine/05-health-score.md).
- The change-log reflects the **committed** history. It is generated from the `Changeset`, so it
  exactly matches what undo/redo and the Diff Viewer show.

Example Markdown header:

```
# Import Doctor — Change Log
Source: payroll_2026.xlsx       Generated: 2026-06-28 10:09
Health: 96 → 99 (+3)            Total: 2,226 cells across 2,202 rows

## Normalize dates (ISO)  — rule date.format — 980 cells
  row 12  Hire Date:  01/02/2026  →  2026-01-02
  ...
```

---

## 10. Edge cases

| Case | Behavior |
|------|----------|
| No changes staged | Empty `Changeset` (counts 0); viewer shows "No differences". |
| Cell fixed then reverted to original by a later fix | Net `old == new` ⇒ no `CellChange` emitted (idempotent). |
| Multiple fixes to the same cell | Last `new_value` vs original `old_value`; `txn_id`/`kind` reflect the latest committed change; per-step history available via groups. |
| Manual edit (no rule) | `rule_id = None`, `kind = CUSTOM/NORMALIZE` per edit metadata; label "Manual edit". |
| Row dropped then a fix targets it | Drop wins; cell changes on dropped rows are suppressed (../03-engine/06-fix-engine.md §9). |
| Sorting/filtering active in the grid | Diff is keyed by logical `(row, column)`, independent of view order; viewer maps view rows → logical rows. |
| Undo of a transaction | `apply_delta(..., "revert")` removes that `ChangeGroup`; summary/index updated; signals fire. |

---

## 11. Open questions / Future

- **Schema/structural diff** (added/removed/renamed columns, type changes) as first-class
  records alongside value changes.
- **Three-way diff** (original vs two candidate fix sets) for comparing profiles.
- **Diff against an external baseline file** (not just original-vs-staged), for re-import
  reconciliation.
- **Inline character-level highlight** within a changed string cell (sub-cell diff).
- **Streaming change-log signing** for tamper-evident audit trails (Enterprise tier).
