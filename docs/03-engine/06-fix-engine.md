# Fix Engine

**Document:** 03-engine/06-fix-engine.md
**Status:** Draft v1.0
**Last updated:** 2026-06-28
**Related:** ../03-engine/01-rule-engine.md, ../03-engine/07-undo-redo.md, ../03-engine/08-diff-engine.md, ../03-engine/05-health-score.md, ../02-architecture/02-domain-model.md, ../02-architecture/03-application-services.md, ../02-architecture/08-crash-recovery.md, ../05-ui-ux/06-diff-viewer-ui.md

## Purpose

The Fix Engine turns detected `Issue`s into safe, reversible changes against the dataset.
It defines the `Fixer` port (the repairer paired to a `Rule` by `rule_id`), the in-memory
**staging** layer where all changes accumulate before an explicit Apply/Discard, and the
production of reversible `FixCommand`s consumed by the undo/redo system. The original source
file is **never** mutated; every change is previewable, counted, and revocable.

---

## Table of Contents

1. [Concepts and vocabulary](#1-concepts-and-vocabulary)
2. [Ports and data model](#2-ports-and-data-model)
3. [The `Fixer` interface](#3-the-fixer-interface)
4. [Rule ↔ Fixer pairing by `rule_id`](#4-rule--fixer-pairing-by-rule_id)
5. [The staging layer](#5-the-staging-layer)
6. [Fix modes: auto-fix, bulk-fix, Fix All](#6-fix-modes-auto-fix-bulk-fix-fix-all)
7. [Preview and affected-count confirmation](#7-preview-and-affected-count-confirmation)
8. [From `Fix` to reversible `FixCommand`](#8-from-fix-to-reversible-fixcommand)
9. [Conflict handling](#9-conflict-handling)
10. [Confidence on suggested fixes](#10-confidence-on-suggested-fixes)
11. [Safe-fix guarantees](#11-safe-fix-guarantees)
12. [Example fixer (pseudocode)](#12-example-fixer-pseudocode)
13. [Failure modes](#13-failure-modes)
14. [Open questions / Future](#14-open-questions--future)

---

## 1. Concepts and vocabulary

| Term | Meaning |
|------|---------|
| **Fixer** | A repairer implementing the `Fixer` port; proposes/produces a change for one issue or a class of issues. Paired to a `Rule` by `rule_id`. |
| **Fix** | A concrete, scoped change proposal: `old_value → new_value` at a location, plus a human label and confidence. |
| **FixCommand** | A *reversible* command wrapping one or more cell mutations; `apply()`/`revert()`. The unit of undo. |
| **Staging** | The in-memory overlay holding uncommitted cell mutations on top of the parsed `Dataset`. |
| **Apply** | Promote the staged changes into the working dataset state (still in-memory; source untouched) and push a `FixCommand` onto the undo stack. |
| **Discard** | Drop staged changes without committing. |
| **Transaction** | A group of `FixCommand`s treated as one undoable unit (one bulk-fix = one transaction). |

The Fix Engine lives in the **application layer** (`application/fix_service.py`) and depends
only on `domain/` ports. Fixers themselves are pure `domain`-compatible objects registered
into the `RuleRegistry` (see ../03-engine/01-rule-engine.md and ../04-plugins/01-plugin-architecture.md).

---

## 2. Ports and data model

```python
# domain/model.py  (canonical names; see ../02-architecture/02-domain-model.md)

@dataclass(frozen=True)
class CellLocation:
    row: int                 # 0-based logical row index in the Dataset
    column: str              # column name (stable key)

@dataclass(frozen=True)
class Fix:
    """A single proposed change to one cell. Immutable proposal object."""
    rule_id: str             # which rule/fixer produced this
    location: CellLocation
    old_value: object | None
    new_value: object | None
    label: str               # plain-language, e.g. "Trim whitespace"
    confidence: float        # 0.0..1.0 (1.0 = deterministic/certain)

class FixKind(enum.Enum):
    NORMALIZE   = "normalize"     # whitespace, case, unicode
    REFORMAT    = "reformat"      # dates, numbers, phone
    FILL        = "fill"          # default/derived value for missing
    REPLACE     = "replace"       # enum/lookup correction
    DROP_ROW    = "drop_row"      # delete an offending row
    DEDUPLICATE = "deduplicate"   # collapse duplicate group
    CUSTOM      = "custom"        # plugin-defined
```

`FixKind` is surfaced to the Diff Viewer for color-coding (see ../05-ui-ux/06-diff-viewer-ui.md).

---

## 3. The `Fixer` interface

```python
# domain/ports.py

class Fixer(Protocol):
    rule_id: str                      # MUST equal the paired Rule.rule_id
    kind: FixKind

    def can_fix(self, issue: Issue, ds: Dataset) -> bool:
        """Cheap predicate: is this fixer applicable to this issue right now?"""

    def propose(self, issue: Issue, ds: Dataset) -> Fix | None:
        """Produce a single Fix proposal for one issue, or None if not fixable.
        Pure: reads ds, returns a proposal; MUST NOT mutate ds."""

    def propose_bulk(
        self, issues: Sequence[Issue], ds: Dataset
    ) -> Iterable[Fix]:
        """Produce Fixes for many issues of the same rule_id. Default impl maps
        propose() over issues; fixers may override for batch efficiency
        (e.g. compute a column-wide format once)."""
```

Key contracts:

- `propose()`/`propose_bulk()` are **pure**: they read the `Dataset` and emit `Fix`
  proposals; they never write. Mutation happens only through `FixCommand.apply()` against
  the staging layer, orchestrated by `FixService`.
- A fixer that cannot improve a value returns `None` (or omits it from the bulk iterable).
- Fixers are deterministic (ADR-001, ../09-adr/ADR-001-no-ai-in-core.md): same input ⇒ same
  proposal. Confidence is a static/derived property, not a model probability.

---

## 4. Rule ↔ Fixer pairing by `rule_id`

Each `Rule` may have **zero or one** built-in `Fixer` sharing its `rule_id`. The registry
indexes both:

```
RuleRegistry
 ├─ rules:   dict[str, Rule]      # rule_id -> Rule
 └─ fixers:  dict[str, Fixer]     # rule_id -> Fixer   (sparse; not every rule is fixable)
```

```python
fixer = registry.fixer_for(issue.rule_id)   # -> Fixer | None
```

- If `fixer_for` returns `None`, the issue is **report-only**: the UI shows it but offers no
  auto-fix action (manual edit still possible via the grid).
- Plugins register additional `(rule, fixer)` pairs via the `importdoctor.fixers` entry-point
  group (../04-plugins/02-plugin-sdk.md). A plugin fixer may target a built-in `rule_id`
  (override) or its own.
- Override precedence: explicit user/profile selection > plugin > built-in. Conflicts are
  resolved at registration and logged.

---

## 5. The staging layer

All fixes write to an in-memory **staging overlay**, never directly to the parsed dataset and
never to disk source.

```
            read-through                 write-through (staged)
 UI grid ──────────────►  StagingDataset  ──────────────►  overlay: dict[CellLocation, Cell]
                                │ get(r,c): overlay.get((r,c)) or base.get(r,c)
                                ▼
                          base Dataset (Arrow-backed, immutable view)
```

```python
# application/staging.py

class StagingDataset(Dataset):           # implements the Dataset Protocol
    base: Dataset
    overlay: dict[CellLocation, object]  # only changed cells
    dropped_rows: set[int]               # rows staged for deletion

    def get(self, row: int, col: str) -> object: ...   # overlay first, else base
    def stage(self, loc: CellLocation, value: object) -> None: ...
    def unstage(self, loc: CellLocation) -> None: ...
    def staged_count(self) -> int: ...
    def is_dirty(self) -> bool: ...
```

Properties:

- **Sparse & cheap.** Only changed cells are stored; a 1M-row dataset with 200 fixes holds
  200 overlay entries. Memory is bounded by *number of changes*, not dataset size.
- **Arrow base stays immutable.** The base `Dataset` (../02-architecture/06-large-file-streaming.md)
  is a read-only columnar view; staging never copies the whole table.
- **Read-through.** The UI model, the Diff Engine, and re-validation all read through the
  staging dataset, so they "see" pending changes consistently.

### Explicit Apply vs Discard

Staging accumulates proposals (from a preview) that are not yet committed to history:

| Action | Effect |
|--------|--------|
| **Apply** | Materialize staged changes as a `FixCommand`/transaction, push to the undo stack, recompute health + diff, flush the crash-recovery journal (../02-architecture/08-crash-recovery.md). Overlay entries become part of the committed working state. |
| **Discard** | Clear the staged-but-uncommitted overlay deltas; working state unchanged; nothing pushed to history. |

> Distinction: *staging overlay* always holds the current committed working state plus any
> in-flight proposal. "Apply" commits the in-flight proposal to history; "Discard" rolls the
> overlay back to the last committed state. See ../03-engine/07-undo-redo.md for how committed
> state relates to the undo/redo stacks.

---

## 6. Fix modes: auto-fix, bulk-fix, Fix All

### 6.1 Auto-fix (single issue)

```python
def auto_fix(self, issue: Issue) -> FixPreview:
    fixer = self.registry.fixer_for(issue.rule_id)
    if fixer is None or not fixer.can_fix(issue, self.staged):
        raise NotFixableError(issue)
    fix = fixer.propose(issue, self.staged)
    return self._build_preview([fix])      # one-cell preview, awaiting Apply
```

### 6.2 Bulk-fix (one rule across all matching issues)

Apply the same fixer to **every** issue of a given `rule_id` (optionally filtered by current
view/selection):

```python
def bulk_fix(self, rule_id: str, scope: IssueScope = IssueScope.ALL) -> FixPreview:
    fixer = self.registry.fixer_for(rule_id)
    issues = self.issues.select(rule_id=rule_id, scope=scope)
    fixes  = list(fixer.propose_bulk(issues, self.staged))
    return self._build_preview(fixes)      # grouped into ONE transaction on Apply
```

`scope` may be `ALL`, `VISIBLE` (respect active filters/sort), or `SELECTION`.

### 6.3 "Fix All" suggestion flow

"Fix All" aggregates every **high-confidence, non-conflicting** fix across all fixable rules
into a single reviewable preview, then commits as one transaction:

```
Issues ──► for each fixable rule_id ──► propose_bulk()
        ──► collect Fix proposals
        ──► filter: confidence ≥ threshold (default 0.90, configurable)
        ──► resolve conflicts (§9)  ──► dedupe to last-writer per cell
        ──► FixPreview { fixes, affected_rows, affected_cells, per-rule counts }
        ──► [user reviews diff + counts] ──► Apply (one transaction) | Discard
```

Low-confidence proposals are listed separately as *suggestions* and are **not** auto-included;
the user opts in per rule. This keeps "Fix All" safe by default.

---

## 7. Preview and affected-count confirmation

Every fix mode produces a `FixPreview` **before** anything is committed:

```python
@dataclass(frozen=True)
class FixPreview:
    fixes: tuple[Fix, ...]
    affected_cells: int
    affected_rows: int
    per_rule: dict[str, int]          # rule_id -> count
    changeset: Changeset              # structured diff (see 08-diff-engine.md)
    conflicts: tuple[Conflict, ...]   # unresolved overlaps, if any
```

Flow:

1. User triggers auto/bulk/Fix-All.
2. Engine stages the proposed cells (overlay) and builds the `FixPreview`.
3. UI shows a confirmation dialog: *"This will change 1,204 cells across 1,180 rows."* plus a
   link to open the side-by-side Diff Viewer (../05-ui-ux/06-diff-viewer-ui.md).
4. **Apply** → commit as a `FixCommand`/transaction; **Discard** → unstage.

Bulk operations above a configurable threshold (`fix.confirm_threshold`, default 1) always
require explicit confirmation. The `Changeset` for the preview is produced by the Diff Engine
reading through the staging overlay, so the preview is exactly what will be committed.

---

## 8. From `Fix` to reversible `FixCommand`

A `Fix` (proposal) becomes a `FixCommand` (executable, reversible) at Apply time:

```python
@dataclass
class CellEdit:
    location: CellLocation
    old_value: object | None
    new_value: object | None

class FixCommand:
    label: str
    rule_id: str | None
    kind: FixKind
    edits: list[CellEdit]            # ≥1; bulk fix => many edits in one command/transaction

    def apply(self, staged: StagingDataset) -> None:
        for e in self.edits:
            staged.stage(e.location, e.new_value)

    def revert(self, staged: StagingDataset) -> None:
        for e in reversed(self.edits):
            staged.stage(e.location, e.old_value)   # restore captured old_value
```

- `old_value` is **captured from the staging dataset at Apply time** (read-through), so
  `revert()` restores the exact prior cell — correct even when fixes stack on the same cell.
- A single auto-fix → a `FixCommand` with one `CellEdit`.
- A bulk-fix / Fix All → one `FixCommand` (or a `Transaction` wrapping several), recorded as a
  single undoable step. See ../03-engine/07-undo-redo.md.
- After `apply()`, `FixService` recomputes the health score (../03-engine/05-health-score.md),
  refreshes the `Changeset` (../03-engine/08-diff-engine.md), and journals the command
  (../02-architecture/08-crash-recovery.md).

---

## 9. Conflict handling

Conflicts arise when two fixes target the **same cell** (overlapping edits), or when a fix
would invalidate the precondition of another.

Detection (during preview assembly):

```python
@dataclass(frozen=True)
class Conflict:
    location: CellLocation
    contenders: tuple[Fix, ...]     # ≥2 fixes targeting the same cell
    reason: str
```

Resolution policy (deterministic, configurable):

| Situation | Default policy |
|-----------|----------------|
| Two fixes, same cell, same `new_value` | Collapse to one (no conflict). |
| Two fixes, same cell, different `new_value` | Keep the **higher-confidence** fix; if tied, keep the one whose rule has higher priority; if still tied, deterministic by `rule_id` order. Loser reported in `conflicts`. |
| Fix B's precondition broken by Fix A | Order edits by rule dependency; B re-proposed against post-A staged state; if still invalid, B dropped and reported. |
| Row-drop vs cell-edit on same row | Row-drop wins; cell-edits on a dropped row are discarded. |

- Conflicts in a "Fix All" preview are surfaced in the dialog; the user can override the
  auto-resolution per cell before Apply.
- For ordinary bulk-fix on a single `rule_id`, intra-rule conflicts are rare by construction
  (each issue maps to a distinct cell); the engine still de-duplicates to **last-writer-wins**
  per cell within the transaction.

---

## 10. Confidence on suggested fixes

`Fix.confidence ∈ [0,1]` expresses how certain a deterministic transformation is *appropriate*
(not a probability from a model):

| Confidence | Examples |
|-----------|----------|
| 1.0 | Trim trailing whitespace; strip BOM; collapse internal double spaces. |
| 0.95 | Normalize date `01/02/2026` → ISO **when** schema declares the locale/format. |
| 0.80 | Enum correction via exact case-insensitive match to allowed values. |
| 0.60 | Fuzzy enum correction (closest allowed value above similarity threshold). |
| ≤0.50 | Inferred default for a missing required value. |

- Default "Fix All" includes only `confidence ≥ fix.fix_all_threshold` (default **0.90**).
- The UI renders confidence as a badge and groups *suggested* (lower-confidence) fixes for
  opt-in. Thresholds are configurable per profile (../02-architecture/10-configuration.md).

---

## 11. Safe-fix guarantees

1. **Source is never mutated.** All changes live in the in-memory staging overlay; export
   writes a *new* file (../03-engine/10-export-engine.md). The original on disk is read-only
   from the engine's perspective.
2. **Every change is reversible.** Each committed change is a `FixCommand` with captured
   `old_value`; undo is total.
3. **Nothing commits without intent.** Auto/bulk/Fix-All all route through a preview +
   explicit Apply.
4. **Deterministic.** No AI/randomness in the core (ADR-001). Re-running a fix on identical
   input yields identical output — essential for golden-file tests
   (../07-quality/01-testing-strategy.md).
5. **Crash-safe.** Committed transactions are journaled atomically (temp + rename); on restart
   the applied-fix journal is replayed against a fresh parse to reach the prior state
   (../02-architecture/08-crash-recovery.md).
6. **Isolated failures.** A fixer that raises is caught at the service boundary, the
   transaction is rolled back from staging, and a plain-language error is shown
   (../02-architecture/07-error-handling-and-logging.md).

---

## 12. Example fixer (pseudocode)

A whitespace-normalization fixer paired to rule `whitespace.trim`:

```python
# infrastructure/fixers/whitespace.py
from domain.ports import Fixer
from domain.model import Fix, FixKind, CellLocation, Issue, Dataset
from domain.registry import register

@register.fixer
class TrimWhitespaceFixer(Fixer):
    rule_id = "whitespace.trim"
    kind = FixKind.NORMALIZE

    def can_fix(self, issue: Issue, ds: Dataset) -> bool:
        v = ds.get(issue.location.row, issue.location.column)
        return isinstance(v, str) and v != v.strip()

    def propose(self, issue: Issue, ds: Dataset) -> Fix | None:
        loc = issue.location
        old = ds.get(loc.row, loc.column)
        if not isinstance(old, str):
            return None
        new = " ".join(old.split())          # trim + collapse internal runs
        if new == old:
            return None
        return Fix(
            rule_id=self.rule_id, location=loc,
            old_value=old, new_value=new,
            label="Trim whitespace", confidence=1.0,
        )

    # propose_bulk uses the default (map propose over issues); a date fixer
    # would override propose_bulk to detect the column format once.
```

Bulk/format example (sketch): a `date.format` fixer overrides `propose_bulk` to infer the
dominant source date pattern across the column once, then map each issue to an ISO `new_value`
using that single inferred pattern — deterministic and far cheaper than per-cell inference.

---

## 13. Failure modes

| Failure | Handling |
|---------|----------|
| Fixer raises during `propose`/`propose_bulk` | Catch at service boundary; exclude that fix; report to log; preview continues with remaining fixes. |
| Fixer raises during `apply` | Roll back the whole transaction from staging (partial edits unwound); show error; nothing committed. |
| `fixer_for(rule_id)` is `None` | Issue is report-only; no auto-fix offered. |
| Concurrent edit (user manually edits a cell during preview) | Preview invalidated; recompute against current staging before Apply (optimistic check on `old_value`). |
| Memory pressure from very large bulk | Bulk edits stream; `FixCommand.edits` may be chunk-journaled; see ../03-engine/07-undo-redo.md memory section. |

---

## 14. Open questions / Future

- **Partial-accept of a bulk preview** (commit a subset of proposed cells as the transaction).
  MVP commits the whole reviewed preview; per-cell exclusion is a documented enhancement.
- **Fixer dependency graph** for ordered multi-rule "Fix All" (beyond confidence + priority).
- **Merge UI** for duplicate groups (detection ships in ../03-engine/03-duplicate-detection.md;
  interactive merge is post-MVP).
- **Macro/replay**: saving an applied-fix sequence as a reusable recipe across files.
