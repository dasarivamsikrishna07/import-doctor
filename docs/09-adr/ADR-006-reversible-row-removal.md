# ADR-006: Reversible Row Removal (Dataset Visibility Overlay)

**Status:** Accepted
**Date:** 2026-08-04
**Related:** [ADR-002-hexagonal-architecture.md](ADR-002-hexagonal-architecture.md), [ADR-005-threading-model.md](ADR-005-threading-model.md), [../02-architecture/02-domain-model.md](../02-architecture/02-domain-model.md), [../02-architecture/06-large-file-streaming.md](../02-architecture/06-large-file-streaming.md), [../03-engine/03-duplicate-detection.md](../03-engine/03-duplicate-detection.md), [../03-engine/06-fix-engine.md](../03-engine/06-fix-engine.md), [../03-engine/07-undo-redo.md](../03-engine/07-undo-redo.md)

## Context

Duplicate detection (`ExactDuplicateDetector`), the review UI (`DuplicateReviewView`), and the
merge model (`DuplicateService.merge_candidates` → keep survivor, drop the rest) are all built.
But the product cannot **remove** duplicate rows because the `Dataset` port exposes no
row-deletion:

```
Dataset: columns, n_rows, get, set, iter_column, chunks   # cell-level only
```

Everything downstream of parsing is built on two invariants we must not break:

1. **Reversibility** — every mutation is a `FixCommand` on a single `CommandStack`
   (apply/revert is an exact inverse); Undo/Redo must work across cell edits *and* row removals.
2. **Source immutability** — the parsed base and the user's file are never mutated; all changes
   live in an in-memory staging layer.

We also must preserve **determinism** (ADR-001), **streaming/chunked** access
([../02-architecture/06-large-file-streaming.md](../02-architecture/06-large-file-streaming.md)),
and the purity of `domain/` (ADR-002) — a `FixCommand` may only touch a `Dataset` through the port.

## Decision

**Add a reversible, staging-level row-visibility overlay to the `Dataset`, exposed through two new
port methods, and drive it with a `DropRowsCommand` committed to the existing `CommandStack`.**

### Port additions

```python
def drop_rows(self, rows: Sequence[int]) -> tuple[int, ...]:
    """Hide the given VISIBLE rows from all reads/iteration (staging only).
    Returns opaque, stable row ids for a later restore_rows(); reversible; source untouched."""

def restore_rows(self, row_ids: Sequence[int]) -> None:
    """Un-hide rows previously hidden, by the ids returned from drop_rows()."""
```

### Semantics

- The dataset keeps a `_dropped: set[int]` of **stable row ids** (the original base-row index).
  These ids never change and are the opaque tokens `drop_rows` returns / `restore_rows` accepts.
- **The whole read surface presents a compacted *visible* view.** `n_rows()` returns the visible
  count; `get`/`set`/`iter_column`/`chunks` address rows by their **position in the visible
  sequence** (0-based, contiguous). Internally the adapter maps visible index → stable id.
- The existing sparse **cell overlay** (`{(stable_id, col): value}`) is unchanged; it is keyed by
  stable id, so a dropped-then-restored row keeps any edits it had.
- **`drop_rows` takes visible indices** (what detection/validation/the grid just reported) and
  returns the stable ids it hid; **`restore_rows` takes those stable ids** (a hidden row has no
  visible index, so restore must use the stable id — hence `drop_rows` returns them).

### Command

`DropRowsCommand(label, rows)` implements the `FixCommand` protocol:
`apply` = `ids = dataset.drop_rows(rows)` (captured on the command); `revert` =
`dataset.restore_rows(ids)`; `to_changeset()` = empty `Changeset` (row removals are not cell
edits); `targets` = `()`. It is committed to the same `CommandStack` as `EditCommand`, so Undo/Redo
treat a removal like any other reversible step.

### Correctness under Undo/Redo (the load-bearing invariant)

Commands store **view (visible) coordinates**, exactly as `EditCommand` already does. This is safe
because the `CommandStack` is strictly **LIFO**: when reverting command *C*, every command applied
after *C* has already been reverted, so the dataset — including its visible→stable mapping — is in
the exact state it had immediately after *C* was applied. Therefore `C.revert` observes the same
coordinate mapping that `C.apply` established. Redo re-applies in original order after undo, so the
same invariant holds. No renumbering of stable ids ever occurs.

### Backward compatibility

With `_dropped` empty, visible index == stable id and every method is byte-identical to today's
behavior. All existing datasets, rules, fixers, exporters, and tests are unaffected until a row is
actually dropped.

## Consequences

**Positive**
- Duplicate **removal** becomes possible and fully reversible; export and re-validation
  automatically reflect removals because they iterate `chunks()` (compacted).
- One uniform Undo/Redo model for cell edits and row removals (same stack, same UX).
- Source file and parsed base remain untouched (staging only).
- Determinism preserved: stable ids are deterministic, ordering is by stable id.

**Negative / trade-offs**
- The `Dataset` port grows by two methods; every implementer (Arrow adapter, test fakes) must
  provide them. Accepted — it is the minimal surface for reversible removal.
- Dropped base rows remain resident in memory (hidden, not freed). Acceptable: removals are small
  relative to the dataset and must be restorable for Undo.
- A future spill/mmap backend must honor the visibility overlay (noted for that work).

**Neutral**
- No change to `DatasetChunk` (still `start_row`/`n_rows`/`data`), now over the visible view.
- Row-scoped `Issue` locations and `DuplicateGroup` indices are always produced against the current
  visible view (validation/detection re-run after every mutation), so they never go stale.

## Alternatives considered

| Alternative | Why rejected |
|---|---|
| **Absolute indexing with "holes"** (keep `n_rows` = total, exclude dropped only from `chunks`) | Forces `DatasetChunk` to carry explicit per-row ids and rewrites the engine/detector offset math; the grid still needs a visible→absolute map. More invasive for no benefit. |
| **Physically rebuild the Arrow table on drop** | Cheap to read but destroys reversibility (can't restore exact prior state/edits) and thrashes memory on repeated edits. Violates the reversibility invariant. |
| **Row deletion outside the command stack** | Breaks the single-undo-history guarantee; Undo/Redo would diverge between edits and removals. |
| **New `RowCommand` protocol separate from `FixCommand`** | Two histories to reconcile; the existing `FixCommand`/`CommandStack` already generalizes (apply/revert/to_changeset), so `DropRowsCommand` fits with no new machinery. |

This ADR is a **locked decision**. A spill/mmap dataset backend, if added, must implement the same
visibility-overlay contract.
