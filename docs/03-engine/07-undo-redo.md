# Undo / Redo (Command Pattern)

**Document:** 03-engine/07-undo-redo.md
**Status:** Draft v1.0
**Last updated:** 2026-06-28
**Related:** ../03-engine/06-fix-engine.md, ../03-engine/08-diff-engine.md, ../03-engine/05-health-score.md, ../02-architecture/03-application-services.md, ../02-architecture/08-crash-recovery.md, ../02-architecture/09-session-management.md, ../05-ui-ux/03-screens-and-layouts.md

## Purpose

Import Doctor's undo/redo system makes every change reversible via the **Command pattern**.
A `FixCommand` knows how to `apply()` and `revert()` itself; `FixService` owns the undo and
redo stacks and exposes a linear, fully reversible history. Bulk operations group into a single
undoable **transaction**, and an Action History panel renders the stack with jump-to-state.

---

## Table of Contents

1. [Design overview](#1-design-overview)
2. [`FixCommand` and transactions](#2-fixcommand-and-transactions)
3. [`FixService`: the stacks](#3-fixservice-the-stacks)
4. [Core operations and signatures](#4-core-operations-and-signatures)
5. [State machine and diagrams](#5-state-machine-and-diagrams)
6. [Redo invalidation on a new action](#6-redo-invalidation-on-a-new-action)
7. [Action History panel and jump-to-state](#7-action-history-panel-and-jump-to-state)
8. [Interaction with staging](#8-interaction-with-staging)
9. [Interaction with the crash-recovery journal](#9-interaction-with-the-crash-recovery-journal)
10. [Memory considerations for large histories](#10-memory-considerations-for-large-histories)
11. [Edge cases](#11-edge-cases)
12. [Open questions / Future](#12-open-questions--future)

---

## 1. Design overview

- **Command pattern.** Each committed change is a `FixCommand` capturing its before/after state
  so it can be replayed or reversed without consulting the rule/fixer that produced it.
- **Two stacks.** `FixService` keeps an **undo stack** (applied commands, newest on top) and a
  **redo stack** (commands undone but re-appliable).
- **Linear history (MVP).** A single timeline. Performing a new action after some undos clears
  the redo stack (§6). Branching history is out of scope for MVP.
- **Transactions.** A bulk-fix or "Fix All" is one `Transaction` (a composite command); undo
  reverses the whole group atomically.
- **One source of truth.** All commands mutate the **staging overlay** (../03-engine/06-fix-engine.md),
  never the source file and never the immutable Arrow base.

---

## 2. `FixCommand` and transactions

```python
# domain/commands.py

class Command(Protocol):
    label: str
    def apply(self, staged: StagingDataset) -> None: ...
    def revert(self, staged: StagingDataset) -> None: ...
    def cell_count(self) -> int: ...

class FixCommand(Command):
    label: str
    rule_id: str | None
    kind: FixKind
    edits: list[CellEdit]          # CellEdit(location, old_value, new_value)
    timestamp: float

    def apply(self, staged):  # forward
        for e in self.edits:
            staged.stage(e.location, e.new_value)

    def revert(self, staged): # inverse (reverse order)
        for e in reversed(self.edits):
            staged.stage(e.location, e.old_value)

class Transaction(Command):
    """A group of commands treated as ONE undoable step (e.g. one bulk fix)."""
    label: str
    children: list[Command]

    def apply(self, staged):
        for c in self.children:
            c.apply(staged)

    def revert(self, staged):
        for c in reversed(self.children):   # reverse order = correct inverse
            c.revert(staged)

    def cell_count(self):
        return sum(c.cell_count() for c in self.children)
```

Rules:

- `apply()` and `revert()` are exact inverses. `revert()` always iterates **in reverse order**
  so stacked edits to the same cell unwind correctly.
- `old_value` is captured at apply time from the staging read-through, guaranteeing accurate
  restoration regardless of prior edits.
- A `Transaction` is itself a `Command`, so the stacks store a uniform `Command` type. One
  bulk fix = one entry on the undo stack.

---

## 3. `FixService`: the stacks

```python
# application/fix_service.py

class FixService:
    def __init__(self, staged: StagingDataset, journal: RecoveryJournal,
                 health: HealthService, diff: DiffService, bus: SignalBus): ...
    _undo: list[Command]      # newest on top
    _redo: list[Command]      # newest on top
    _saved_marker: int        # _undo length at last saved/exported state ("clean point")
```

State invariants:

- The **current dataset state** = base + all `apply()` effects of commands in `_undo`.
- `_undo` ordered oldest→newest; top is the most recent.
- `_redo` holds commands that were undone, ready to re-`apply()`.
- `can_undo() == bool(_undo)`, `can_redo() == bool(_redo)`.

---

## 4. Core operations and signatures

```python
def commit(self, cmd: Command) -> None:
    """Called by the fix engine on Apply. Applies, records, clears redo, journals."""
    cmd.apply(self._staged)
    self._undo.append(cmd)
    self._redo.clear()                 # NEW action invalidates redo (see §6)
    self._after_mutation(cmd)          # recompute health + diff, journal append

def undo(self) -> None:
    if not self._undo:
        return
    cmd = self._undo.pop()
    cmd.revert(self._staged)
    self._redo.append(cmd)
    self._after_mutation(cmd, direction="undo")

def redo(self) -> None:
    if not self._redo:
        return
    cmd = self._redo.pop()
    cmd.apply(self._staged)
    self._undo.append(cmd)
    self._after_mutation(cmd, direction="redo")

def jump_to(self, index: int) -> None:
    """Move history pointer to a chosen state (Action History panel). Replays
    undo()/redo() until _undo length == index."""
    while len(self._undo) > index:
        self.undo()
    while len(self._undo) < index and self._redo:
        self.redo()

def begin_transaction(self, label: str) -> "TxnScope": ...
def is_dirty(self) -> bool: return len(self._undo) != self._saved_marker
```

`_after_mutation` emits signals (`historyChanged`, `healthChanged`, `diffChanged`), triggers a
health recompute (../03-engine/05-health-score.md), refreshes the `Changeset`
(../03-engine/08-diff-engine.md), and appends to the recovery journal (§9).

---

## 5. State machine and diagrams

```
                commit(C)                 undo()
   ┌────────────────────────────►  ┌──────────────────────►
 [ undo: A B ]  redo: [ ]          [ undo: A B C ] redo: [ ]
   ◄────────────────────────────┐  ◄──────────────────────┐
                 (C popped)         redo()  / re-apply C

 commit:  push to undo,  CLEAR redo
 undo:    pop undo -> revert -> push to redo
 redo:    pop redo -> apply  -> push to undo
```

Sequence — bulk fix as one transaction:

```
User: "Bulk fix whitespace.trim"
  FixService.begin_transaction("Trim whitespace (1,204 cells)")
    → fixer.propose_bulk(...) → [Fix...]
    → preview + affected-count confirm  (06-fix-engine.md §7)
  User: Apply
    → Transaction(children=[FixCommand(edits=1,204)])
    → FixService.commit(txn)         # ONE undo entry
    → recompute health, refresh diff, journal append
  User: Ctrl+Z
    → FixService.undo()              # all 1,204 cells revert atomically
```

---

## 6. Redo invalidation on a new action

Linear history rule: after one or more `undo()`s, the `_redo` stack holds re-appliable
commands. The moment a **new** `commit()` happens, the redo branch is unreachable and is
**cleared**:

```
undo: [A B C]              undo: [A B]            undo: [A B D]
redo: [ ]     --undo-->    redo: [C]   --commit(D)--> redo: [ ]   (C discarded)
```

This is the standard linear-undo behavior (as in editors/IDEs). The discarded redo commands
are not recoverable from the UI. (A future branching-history mode could preserve them; see §12.)

---

## 7. Action History panel and jump-to-state

The Action History panel (../05-ui-ux/03-screens-and-layouts.md) renders the combined timeline
as an ordered list with the current pointer:

```
 #  Action                              Cells   When
 ──────────────────────────────────────────────────────
 0  (Original)                            —     —
 1  Trim whitespace                     1,204   10:02:11
 2  Normalize dates (ISO)                 980   10:03:40
►3  Fill missing 'Country' = "US"          42   10:05:02     ◄ current
 4  Deduplicate 'Email'                    17   10:06:18   (redo-able, dimmed)
```

- Clicking row **N** calls `jump_to(N)`, replaying `undo()`/`redo()` until the state matches.
  Entries above the pointer are active; entries below (in redo) are dimmed.
- Jump-to-state is **non-destructive navigation**: moving up then committing a new action
  clears the dimmed (redo) entries per §6.
- Each row shows label, affected cell count, and timestamp. Selecting a row can scroll the
  Diff Viewer to that transaction's changes (changes are grouped by transaction; see
  ../03-engine/08-diff-engine.md).

---

## 8. Interaction with staging

- Commands operate exclusively on the `StagingDataset` overlay (../03-engine/06-fix-engine.md §5).
  Undo/redo therefore never touch the immutable Arrow base or the source file.
- The **committed working state** equals base + `_undo` effects. The staging overlay is kept in
  sync with this by `apply()`/`revert()`.
- A preview that is **Discarded** never reaches `commit()`, so it never enters the stacks.
- Manual cell edits in the grid are also wrapped as `FixCommand`s (single `CellEdit`,
  `rule_id=None`, label "Manual edit") and pushed through `commit()`, so they participate in
  undo/redo uniformly.

---

## 9. Interaction with the crash-recovery journal

The undo history is the in-memory truth; durability comes from the **applied-fix journal**
(write-ahead, ../02-architecture/08-crash-recovery.md):

- On each `commit()`, the command is appended to the journal and flushed atomically
  (temp file + `os.replace`). Undo/redo also append journal records (`UNDO`/`REDO`/`JUMP`
  markers) so the persisted sequence reproduces the current pointer.
- Journal record (illustrative):

```json
{"seq": 14, "op": "COMMIT", "label": "Normalize dates (ISO)",
 "rule_id": "date.format", "edits": [{"row": 12, "col": "Hire Date",
 "old": "01/02/2026", "new": "2026-01-02"}], "ts": 1782900220.5}
```

- On restart after an abnormal exit: re-parse the source, replay the journal up to the recorded
  pointer to rebuild `_undo`/`_redo`, and offer "Restore session". Because fixers are
  deterministic (ADR-001), replay is exact.
- Saving a session (../02-architecture/09-session-management.md) persists the journal plus the
  `_saved_marker`; `is_dirty()` drives the unsaved-changes indicator.

---

## 10. Memory considerations for large histories

A `FixCommand` stores `old`/`new` for each edited cell. A bulk fix over 1M rows can hold ~1M
`CellEdit`s. Mitigations:

| Technique | Description |
|-----------|-------------|
| **Sparse edits** | Only *changed* cells are stored, not the whole table. A no-op (new == old) is never recorded. |
| **Value interning** | Repeated `old`/`new` literals (e.g. `"US"`) are interned/dictionary-encoded so a million identical fills cost one stored value + an index array. |
| **Columnar edit batches** | A bulk command may store edits as parallel arrays (`rows[]`, `old[]`, `new[]`) rather than per-cell objects, cutting Python object overhead dramatically. |
| **History cap** | `history.max_commands` (default 200) and `history.max_cells` (default ~5M) bound retained history; oldest entries are coalesced/dropped from the *undo* tail (never affecting current state). |
| **Journal spill** | Beyond the in-memory cap, older command payloads live only in the on-disk journal; the in-memory stack keeps lightweight headers and lazily loads payloads on undo. |
| **Drop-row compaction** | Row deletions store the row's prior values once for restore; large deletions can spill to the journal. |

Configuration keys (../02-architecture/10-configuration.md): `history.max_commands`,
`history.max_cells`, `history.spill_threshold_cells`.

---

## 11. Edge cases

| Case | Behavior |
|------|----------|
| Undo with empty undo stack | No-op; `can_undo()` is false; action disabled in UI. |
| Redo after a new commit | Redo unavailable (stack cleared per §6). |
| New action mid-history (after undos) | Redo stack cleared; new command appended. |
| Stacked edits to the same cell | `old_value` captured per command from current staging; reverse-order revert restores exactly. |
| Transaction partially fails on apply | Whole transaction rolled back; not pushed to stack (../03-engine/06-fix-engine.md §13). |
| Jump-to-state across a transaction | Transaction is atomic — you land before or after it, never inside it. |
| Health/diff after undo | Recomputed by `_after_mutation`; panels update via signals. |
| Source file changed on disk after load | Engine works on the in-memory dataset; replay-on-restore uses the captured parse options; a mismatch warning is shown if the source hash differs. |
| Memory cap reached | Oldest undo entries spill to journal / are coalesced; current state and recent undo depth preserved. |

---

## 12. Open questions / Future

- **Branching (tree) history** preserving redo branches after a divergent action.
- **Named checkpoints / savepoints** the user can label and jump between.
- **Selective undo** (undo command #2 while keeping #3) — requires conflict re-evaluation; not
  in MVP linear model.
- **Cross-session redo** (persisting redo across restarts, not just undo).
- **Per-transaction diff badges** in the history panel summarizing health delta per step.
