# Domain Model

**Document:** 02-architecture/02-domain-model.md
**Status:** Draft v1.0
**Last updated:** 2026-06-28
**Related:** [01-architecture-overview.md](01-architecture-overview.md), [03-application-services.md](03-application-services.md), [04-dependency-injection.md](04-dependency-injection.md), [../06-development/03-data-models-and-interfaces.md](../06-development/03-data-models-and-interfaces.md), [../03-engine/01-rule-engine.md](../03-engine/01-rule-engine.md), [../03-engine/05-health-score.md](../03-engine/05-health-score.md), [../03-engine/06-fix-engine.md](../03-engine/06-fix-engine.md), [../03-engine/08-diff-engine.md](../03-engine/08-diff-engine.md)

## Purpose

This document specifies the pure domain core of Import Doctor: every entity and value object, with field-level detail and type-hinted dataclass/Protocol signatures. It defines invariants, relationships (a class/ER diagram), and explains why the domain imports nothing heavy. These types are the shared vocabulary of the entire codebase; ports that operate on them are catalogued in [../06-development/03-data-models-and-interfaces.md](../06-development/03-data-models-and-interfaces.md).

## Table of Contents

1. [Design principles](#1-design-principles)
2. [Why the domain imports nothing heavy](#2-why-the-domain-imports-nothing-heavy)
3. [Class / ER overview](#3-class--er-overview)
4. [Value objects: Location & CellRef](#4-value-objects-location--cellref)
5. [Severity](#5-severity)
6. [Dataset (Protocol)](#6-dataset-protocol)
7. [Schema](#7-schema)
8. [Issue](#8-issue)
9. [Fix / FixCommand](#9-fix--fixcommand)
10. [Changeset](#10-changeset)
11. [RuleResult](#11-ruleresult)
12. [DuplicateGroup](#12-duplicategroup)
13. [HealthScore](#13-healthscore)
14. [Session](#14-session)
15. [Domain exceptions](#15-domain-exceptions)
16. [Invariants summary](#16-invariants-summary)
17. [Open questions / future](#17-open-questions--future)

---

## 1. Design principles

- **Purity.** Domain types are plain data + behavior with no I/O, no Qt, no pandas. They model the problem (data quality), not the technology.
- **Immutability by default.** Value objects are frozen dataclasses. Mutable state (e.g., `Session`) is explicit and minimal. Commands are the only objects that intentionally mutate a `Dataset`, and they do so reversibly.
- **Plain-language semantics.** User-facing strings on `Issue` and `Fix` are written for accountants/HR/analysts, not engineers.
- **Determinism.** Equality, ordering, and hashing are well defined so the same input yields stable, reproducible results (ADR-001).
- **Protocols over inheritance.** Cross-boundary contracts (`Dataset`, all ports) are `typing.Protocol` structural interfaces, decoupling the core from concrete classes.

All signatures below are **stubs** for specification. Bodies are elided (`...`) except where an invariant must be shown.

---

## 2. Why the domain imports nothing heavy

The domain may import **only** the standard library and `typing`. Concretely it forbids `PySide6`, `pandas`, `pyarrow`, `openpyxl`, `xlrd`, `ijson`, `lxml`, and any network/file I/O. Rationale:

| Reason | Consequence |
|--------|-------------|
| **Testability** | Domain unit tests run in milliseconds with no fixtures, no Qt app, no temp files. |
| **Determinism** | No nondeterministic dependency can leak into validation/fix logic (ADR-001). |
| **Longevity** | The most valuable code is insulated from churn in third-party libraries. |
| **Portability** | The core could be reused in a CLI, a server, or a notebook with no UI/runtime baggage. |
| **Fast import / startup** | Importing the domain does not drag in Qt or Arrow. |
| **Enforceable** | The constraint is verified by import-lint and a subprocess import-smoke test (see [01-architecture-overview.md §12](01-architecture-overview.md#12-boundary-enforcement-import-lint)). |

The cost — defining a `Dataset` Protocol instead of using a pandas `DataFrame` directly — is paid once and bought back many times. The Arrow-backed implementation lives in `infrastructure/dataset/`.

---

## 3. Class / ER overview

```mermaid
classDiagram
    class Dataset {
        <<Protocol>>
        +columns: tuple[ColumnSpec, ...]
        +n_rows() int
        +get(row, col) CellValue
        +set(row, col, value) None
        +iter_column(col) Iterator
        +chunks(size) Iterator~DatasetChunk~
    }
    class ColumnSpec {
        +name: str
        +index: int
        +inferred_type: ColumnType
    }
    class Location {
        <<frozen VO>>
        +scope: LocationScope
        +row: int | None
        +column: str | None
    }
    class CellRef {
        <<frozen VO>>
        +row: int
        +column: str
    }
    class Severity {
        <<enum>>
        ERROR
        WARNING
        INFO
    }
    class Issue {
        <<frozen VO>>
        +rule_id: str
        +severity: Severity
        +message: str
        +location: Location
        +suggested_fix: FixSuggestion | None
    }
    class FixSuggestion {
        +fixer_id: str
        +label: str
        +preview_value: CellValue | None
    }
    class FixCommand {
        <<Protocol>>
        +label: str
        +targets: tuple[CellRef, ...]
        +apply(ds) None
        +revert(ds) None
        +to_changeset() Changeset
    }
    class CellEdit {
        <<frozen VO>>
        +ref: CellRef
        +old_value: CellValue
        +new_value: CellValue
        +fix_type: FixType
    }
    class Changeset {
        +edits: tuple[CellEdit, ...]
        +affected_rows() int
    }
    class Schema {
        +name: str
        +columns: tuple[ColumnRule, ...]
    }
    class ColumnRule {
        +name: str
        +type: ColumnType
        +required: bool
        +constraints: tuple[Constraint, ...]
    }
    class RuleResult {
        +rule_id: str
        +passed: int
        +warnings: int
        +failures: int
        +affected_rows: int
        +total_rows: int
    }
    class DuplicateGroup {
        +key: str
        +member_rows: tuple[int, ...]
        +representative_row: int
        +confidence: float
        +match_kind: MatchKind
    }
    class HealthScore {
        +overall: float
        +dimensions: Mapping~Dimension,float~
        +rule_results: tuple[RuleResult, ...]
    }
    class Session {
        +session_id: str
        +source_ref: SourceRef
        +parse_options: ParseOptions
        +active_schema: Schema | None
        +fix_journal: list[CellEdit]
        +view_state: ViewState
    }

    Issue --> Location
    Issue --> Severity
    Issue --> FixSuggestion
    FixCommand --> CellEdit
    FixCommand --> Changeset
    Changeset --> CellEdit
    CellEdit --> CellRef
    Schema --> ColumnRule
    HealthScore --> RuleResult
    Session --> Schema
    Session --> CellEdit : fix_journal
    Dataset --> ColumnSpec
    DuplicateGroup ..> Dataset : indexes rows of
```

Relationship summary:

- A **`Dataset`** is the tabular subject. Rules read it and produce **`Issue`**s; each issue points to a **`Location`** (which may be a single `CellRef`).
- A **`FixCommand`** mutates the `Dataset` reversibly and can describe itself as a **`Changeset`** of **`CellEdit`**s (used by the diff viewer).
- A **`Schema`** drives schema validation, producing typed `Issue`s.
- A **`RuleResult`** summarizes one rule's run; many `RuleResult`s feed the **`HealthScore`**.
- A **`Session`** ties together the source, parse options, active schema, the fix journal, and view state.

---

## 4. Value objects: Location & CellRef

`Location` describes *where* an issue lives. It generalizes over the rule scopes (cell/column/row/dataset). `CellRef` is the precise cell coordinate used by fixes and diffs.

```python
from __future__ import annotations
from dataclasses import dataclass
from enum import Enum
from typing import TypeAlias

CellValue: TypeAlias = str | int | float | bool | None
"""The only value types the pure domain knows. Adapters normalize source values
into this set; rich types (dates, decimals) are represented canonically as str/number."""


class LocationScope(Enum):
    CELL = "cell"
    COLUMN = "column"
    ROW = "row"
    DATASET = "dataset"


@dataclass(frozen=True, slots=True, order=True)
class CellRef:
    """A precise cell coordinate. Row is 0-based; column is the column NAME
    (stable across reorders), not its index."""
    row: int
    column: str


@dataclass(frozen=True, slots=True)
class Location:
    """Where an Issue applies. `row`/`column` are populated according to `scope`:
      - CELL    → row set, column set
      - COLUMN  → row None, column set
      - ROW     → row set, column None
      - DATASET → row None, column None
    """
    scope: LocationScope
    row: int | None = None
    column: str | None = None

    def as_cell_ref(self) -> CellRef | None:
        """Return a CellRef iff this is a CELL-scoped location, else None."""
        ...
```

**Invariants:**

- `CellRef.row >= 0`; `column` is non-empty and must name a column present in the `Dataset`.
- `Location` field population must match its `scope` (enforced in `__post_init__`).
- Both are frozen and hashable, so they can key dictionaries/sets (e.g., dedupe edits per cell).

---

## 5. Severity

```python
from enum import Enum

class Severity(Enum):
    """Ordered by urgency. Used for sorting, filtering, theming (colorblind-safe
    palette in the UI), and health scoring weights."""
    ERROR = "error"      # data is invalid/unusable; blocks clean export semantics
    WARNING = "warning"  # suspicious but not strictly invalid
    INFO = "info"        # advisory / informational

    @property
    def rank(self) -> int:
        """ERROR=2, WARNING=1, INFO=0 — for sort/threshold comparisons."""
        ...
```

`Severity` is the canonical enum from the brief. Health scoring maps rule outcomes (Passed/Warning/Failed) — see [§13](#13-healthscore) and [../03-engine/05-health-score.md](../03-engine/05-health-score.md). Color tokens for each severity are defined in [../05-ui-ux/02-design-system-and-theming.md](../05-ui-ux/02-design-system-and-theming.md).

---

## 6. Dataset (Protocol)

`Dataset` is the central abstraction: a tabular store that hides its backing implementation (Arrow columnar, with spill/mmap for very large files) from the core. Rules, fixers, the schema validator, and exporters all work against this Protocol. The concrete implementation lives in `infrastructure/dataset/arrow_dataset.py`.

```python
from __future__ import annotations
from typing import Protocol, Iterator, Sequence, runtime_checkable
from dataclasses import dataclass
from enum import Enum


class ColumnType(Enum):
    STRING = "string"
    INTEGER = "integer"
    FLOAT = "float"
    BOOLEAN = "boolean"
    DATE = "date"
    DATETIME = "datetime"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class ColumnSpec:
    """Describes one column. `index` is the current positional order; `name` is
    the stable identity used by CellRef/Location."""
    name: str
    index: int
    inferred_type: ColumnType = ColumnType.UNKNOWN


@dataclass(frozen=True, slots=True)
class DatasetChunk:
    """A contiguous row-window of a Dataset. `start_row` is the absolute row index
    of the first row in this chunk. Columns are aligned to the Dataset's columns."""
    start_row: int
    n_rows: int
    # column-name -> values for this window (order matches Dataset.columns)
    data: "Mapping[str, Sequence[CellValue]]"


@runtime_checkable
class Dataset(Protocol):
    """Tabular abstraction. Implementations MUST be safe to read from a worker
    thread; mutation (`set`) is performed only via FixCommands and serialized by
    the application layer. Implementations stream — `chunks()` must not require
    loading the entire dataset into memory."""

    @property
    def columns(self) -> tuple[ColumnSpec, ...]:
        """Ordered column specs. Stable identity is the column NAME."""
        ...

    def n_rows(self) -> int:
        """Total row count. May be exact only after a full streaming pass; for
        in-progress imports implementations expose the count parsed so far."""
        ...

    def get(self, row: int, col: str) -> CellValue:
        """Read one cell. `col` is a column name. Raises KeyError/IndexError
        (domain-wrapped) on out-of-range access."""
        ...

    def set(self, row: int, col: str, value: CellValue) -> None:
        """Write one cell into the in-memory STAGING layer. The original source
        file is NEVER mutated (see ../03-engine/06-fix-engine.md). Only invoked by
        FixCommand.apply / revert."""
        ...

    def iter_column(self, col: str) -> Iterator[CellValue]:
        """Stream a single column's values top to bottom (columnar-friendly)."""
        ...

    def chunks(self, size: int) -> Iterator[DatasetChunk]:
        """Yield row-windows of `size` rows. The engine uses this for per-chunk
        rule execution; size is chosen by the large-file strategy."""
        ...
```

**Invariants & contract:**

- Column **names are unique** and serve as stable identity; positional `index` may change if columns are reordered, but `name` does not.
- `get`/`set`/`iter_column` accept a **`ColumnRef` (name `str` or index `int`)**. The column
  **name is the stable identity** (survives reordering) and is what `CellRef`/`Location` store;
  index access is offered for columnar-performance call sites. (Implemented decision,
  2026-06-28, reconciling the engine docs which had shown index-only access.)
- `chunks(size)` partitions all rows exactly once, in order, non-overlapping.
- Reads are thread-safe for workers; writes are serialized to the main thread by the application layer.
- The Protocol says nothing about Arrow, pandas, or files — that detail is confined to the adapter. See [../06-development/03-data-models-and-interfaces.md](../06-development/03-data-models-and-interfaces.md) and [../03-engine/09-parsers.md](../03-engine/09-parsers.md).

---

## 7. Schema

A `Schema` is a user-defined (or inferred) contract describing expected columns, types, and constraints. It is JSON-serializable, saveable/loadable, and drives the `SchemaValidator` port.

```python
from __future__ import annotations
from dataclasses import dataclass, field
from enum import Enum


class ConstraintKind(Enum):
    REGEX = "regex"
    RANGE = "range"
    ENUM = "enum"
    UNIQUE = "unique"
    FORMAT = "format"   # e.g. email, date(format), iban


@dataclass(frozen=True, slots=True)
class Constraint:
    """A single column constraint. `params` carries kind-specific settings, e.g.
    {'pattern': r'^\\d{5}$'} for REGEX, {'min': 0, 'max': 120} for RANGE,
    {'values': [...]} for ENUM, {'format': 'email'} for FORMAT."""
    kind: ConstraintKind
    params: "Mapping[str, object]" = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ColumnRule:
    """Expectations for one column in a Schema."""
    name: str
    type: ColumnType = ColumnType.UNKNOWN
    required: bool = False
    constraints: tuple[Constraint, ...] = ()


@dataclass(frozen=True, slots=True)
class Schema:
    """A named set of column rules. Serializable to/from JSON. Can be inferred as
    a draft from a sample (see SchemaService / ../03-engine/04-schema-validation.md)."""
    name: str
    columns: tuple[ColumnRule, ...]
    version: int = 1

    def column(self, name: str) -> ColumnRule | None:
        ...
```

**Invariants:** column names within a schema are unique; a `UNIQUE` constraint takes no params; `REGEX` requires a `pattern`; `RANGE` requires at least one of `min`/`max`; `ENUM` requires a non-empty `values` list. Validation logic lives in the `SchemaValidator` adapter; the schema itself is pure data. See [../03-engine/04-schema-validation.md](../03-engine/04-schema-validation.md).

---

## 8. Issue

An `Issue` is a single detected problem, expressed in plain language. It is the primary unit streamed from validation to the UI in batches.

```python
from __future__ import annotations
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class FixSuggestion:
    """A non-binding hint that a fix is available for this issue. The actual,
    reversible change is produced by the paired Fixer (by `fixer_id`)."""
    fixer_id: str
    label: str                      # plain-language, e.g. "Trim leading spaces"
    preview_value: CellValue | None = None  # proposed new value, if single-cell


@dataclass(frozen=True, slots=True)
class Issue:
    """One detected data-quality problem.
      - rule_id: identity of the detecting Rule (also pairs to a Fixer)
      - severity: ERROR | WARNING | INFO
      - message: plain-language description for non-technical users
      - location: where it applies (cell/column/row/dataset)
      - suggested_fix: optional available repair
    """
    rule_id: str
    severity: Severity
    message: str
    location: Location
    suggested_fix: FixSuggestion | None = None
```

**Invariants:**

- `rule_id` must reference a registered `Rule` in the `RuleRegistry`.
- `message` is non-empty and written for end users (no stack traces, no jargon).
- If `suggested_fix` is present, `fixer_id` must reference a `Fixer` paired to `rule_id`.
- `Issue` is frozen/hashable so duplicates can be de-duplicated and issues can be set-membership tested.
- Issues are **value objects** — they carry no behavior; remediation lives in `Fixer`/`FixCommand`. See [../03-engine/01-rule-engine.md](../03-engine/01-rule-engine.md).

---

## 9. Fix / FixCommand

A fix is a **reversible command** (Command pattern). `FixCommand` is the Protocol; `CellEdit` is the atomic value object it records. `FixService` owns undo/redo stacks of these commands; bulk operations group many edits into one transaction. See [../03-engine/06-fix-engine.md](../03-engine/06-fix-engine.md) and [../03-engine/07-undo-redo.md](../03-engine/07-undo-redo.md).

```python
from __future__ import annotations
from dataclasses import dataclass
from enum import Enum
from typing import Protocol, runtime_checkable


class FixType(Enum):
    """Drives diff color-coding and change-log categorization."""
    EDIT = "edit"            # value changed
    FILL = "fill"            # empty -> value
    CLEAR = "clear"          # value -> empty
    TRIM = "trim"            # whitespace normalization
    REFORMAT = "reformat"    # canonical reformat (date, number, case)
    DEDUPE = "dedupe"        # remove/merge duplicate
    REPLACE = "replace"      # find/replace style


@dataclass(frozen=True, slots=True)
class CellEdit:
    """The atomic, reversible unit of change recorded by a FixCommand."""
    ref: CellRef
    old_value: CellValue
    new_value: CellValue
    fix_type: FixType


@runtime_checkable
class FixCommand(Protocol):
    """A reversible change to a Dataset (Command pattern). A bulk fix is a single
    FixCommand wrapping many CellEdits so it is one undoable transaction."""

    @property
    def label(self) -> str:
        """Plain-language action name shown in the Action History panel."""
        ...

    @property
    def targets(self) -> tuple[CellRef, ...]:
        """The cells this command affects (for preview / affected-count)."""
        ...

    def apply(self, dataset: Dataset) -> None:
        """Apply all edits to the dataset's STAGING layer. Must capture enough
        state to revert exactly. Idempotent re-apply after revert must reproduce
        the same result (determinism)."""
        ...

    def revert(self, dataset: Dataset) -> None:
        """Restore the prior state exactly (old_value for each edit)."""
        ...

    def to_changeset(self) -> "Changeset":
        """Describe this command as a structured Changeset for the diff viewer."""
        ...
```

**Invariants:**

- `apply` then `revert` returns the `Dataset` to byte-identical prior state (round-trip property; covered by tests).
- A command's `targets` equals the set of `ref`s in its `Changeset`.
- The **original source file is never mutated** — commands operate only on the in-memory staging layer; commit/discard is an application-layer decision.
- Commands are deterministic: applying the same command to the same dataset state yields the same edits.

---

## 10. Changeset

A `Changeset` is a structured, value-level description of what changed — the input to the diff engine/viewer (which computes a structured diff, not a text diff). See [../03-engine/08-diff-engine.md](../03-engine/08-diff-engine.md) and [../05-ui-ux/06-diff-viewer-ui.md](../05-ui-ux/06-diff-viewer-ui.md).

```python
from __future__ import annotations
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Changeset:
    """Structured before/after description. The diff viewer renders this; it is
    NOT a text diff. May aggregate edits from one command or a whole session."""
    edits: tuple[CellEdit, ...]

    def affected_rows(self) -> int:
        """Count of distinct rows touched."""
        ...

    def by_type(self) -> "Mapping[FixType, int]":
        """Edit counts grouped by FixType, for the change-log summary."""
        ...
```

**Invariants:** within a single changeset there is at most one edit per `CellRef` (the net effect); edits are ordered deterministically (by `(row, column)`).

---

## 11. RuleResult

A `RuleResult` summarizes one rule's execution over a dataset. It is the bridge between validation and the health score.

> **Implemented (reconciliation #1):** the richer doc-05 shape. `RuleResult` carries
> `dimension`, `evaluated_rows`, and `rule_weight` so the health service aggregates without
> re-deriving them.

```python
from __future__ import annotations
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class RuleResult:
    """Per-rule outcome summary. `affected_rows / evaluated_rows` gives the affected
    ratio used in health-score weighting."""
    rule_id: str
    dimension: Dimension       # the data-quality dimension the rule measures
    passed: int                # cells/rows that satisfied the rule
    warnings: int              # WARNING-severity hits
    failures: int              # ERROR-severity hits
    affected_rows: int         # distinct rows with >=1 issue from this rule
    evaluated_rows: int
    rule_weight: float = 1.0

    @property
    def outcome(self) -> Outcome: ...        # FAILED if failures else WARNING if warnings else PASSED
    @property
    def outcome_score(self) -> float: ...    # Passed=1.0, Warning=0.5, Failed=0.0
    @property
    def affected_ratio(self) -> float: ...   # affected_rows / evaluated_rows (0 if none)
```

**Invariants:** `0 <= affected_rows <= evaluated_rows`; counts non-negative; `rule_weight >= 0`.
The outcome mapping and dimension weighting are defined in
[../03-engine/05-health-score.md](../03-engine/05-health-score.md).

---

## 12. DuplicateGroup

Output of duplicate detection (exact + fuzzy). See [../03-engine/03-duplicate-detection.md](../03-engine/03-duplicate-detection.md).

```python
from __future__ import annotations
from dataclasses import dataclass
from enum import Enum


class MatchKind(Enum):
    EXACT = "exact"     # composite-key hash match over selected columns
    FUZZY = "fuzzy"     # normalized blocking + similarity >= threshold


@dataclass(frozen=True, slots=True)
class DuplicateGroup:
    """A set of rows considered duplicates of one another.
      - key: the composite/blocking key that grouped them
      - member_rows: all row indices in the group (>= 2)
      - representative_row: the chosen survivor / canonical row
      - confidence: 1.0 for EXACT; [threshold, 1.0) for FUZZY
    """
    key: str
    member_rows: tuple[int, ...]
    representative_row: int
    confidence: float
    match_kind: MatchKind
```

**Invariants:** `len(member_rows) >= 2`; `representative_row in member_rows`; `0.0 < confidence <= 1.0` (EXACT ⇒ 1.0). Merge is a documented capability; MVP delivers detection + grouping.

---

## 13. HealthScore

A weighted, multi-dimensional summary of dataset quality with drill-down to issues. See [../03-engine/05-health-score.md](../03-engine/05-health-score.md).

> **Implemented (reconciliation #1):** the richer doc-05 model is canonical. Aggregation lives
> in `application/services/health_service.py` (not `domain/scoring.py`).

```python
from __future__ import annotations
from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum


class Dimension(Enum):
    COMPLETENESS = "completeness"; VALIDITY = "validity"; UNIQUENESS = "uniqueness"
    CONSISTENCY = "consistency"; ACCURACY = "accuracy"; TIMELINESS = "timeliness"

class Outcome(Enum):
    PASSED = "passed"; WARNING = "warning"; FAILED = "failed"   # .score -> 1.0/0.5/0.0

class Band(Enum):
    GOOD = "Good"; FAIR = "Fair"; POOR = "Poor"; CRITICAL = "Critical"  # for_score(overall)


@dataclass(frozen=True, slots=True)
class RuleScore:
    rule_id: str; dimension: Dimension; outcome: Outcome
    affected_rows: int; evaluated_rows: int; rule_weight: float
    score: float            # 1 - (1 - outcome.score) * affected_ratio, in [0, 1]
    issue_count: int

@dataclass(frozen=True, slots=True)
class DimensionScore:
    dimension: Dimension; value: float | None    # 0..100, or None (N/A — no rules)
    weight: float; rules: tuple[RuleScore, ...]

@dataclass(frozen=True, slots=True)
class HealthScore:
    overall: float | None        # 0..100, or None (N/A) — see note
    band: Band | None
    dimensions: tuple[DimensionScore, ...]
    total_rows: int; total_issues: int
    computed_at: float; config_hash: str
    def grade(self) -> str: ...  # band label, or "N/A"

@dataclass(frozen=True, slots=True)
class DimensionWeights:           # defaults: completeness/validity 1.5; others 1.0; timeliness 0.5
    ...

@dataclass(frozen=True, slots=True)
class HealthSnapshot:             # trend-ready point: overall, band, dimensions, at, cause
    ...
```

**Invariants:** `overall` (when set) and each `DimensionScore.value` (when set) are in `[0, 100]`;
`overall`/`band` are both set or both `None`. **N/A:** doc §5 typed `overall` as `float`, but §11
requires empty-dataset / no-rules to read N/A — implemented as `float | None` (reconciliation #1).
Dimension weights are configurable via `ConfigStore` (`health.weights.*`); each rule contributes
per its outcome (1.0/0.5/0.0) scaled by affected-row ratio and `rule_weight`.

---

## 14. Session

A `Session` captures everything needed to reproduce a working state. It is serializable (for save/restore and crash recovery) and is the one substantially **mutable** domain aggregate. See [09-session-management.md](09-session-management.md) and [08-crash-recovery.md](08-crash-recovery.md).

```python
from __future__ import annotations
from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class SourceRef:
    """A reference to the source file — NOT its contents. The source is never
    mutated; this records how to re-open it."""
    path: str
    size_bytes: int
    mtime: float           # for staleness detection on restore
    format: str            # csv|tsv|xlsx|xls|json|xml


@dataclass(frozen=True, slots=True)
class ParseOptions:
    """Format-agnostic + format-specific parse settings captured for reproducibility,
    e.g. delimiter, encoding, header row, sheet name, json record path."""
    encoding: str | None = None
    delimiter: str | None = None
    has_header: bool = True
    sheet: str | None = None
    record_path: str | None = None
    extra: "Mapping[str, object]" = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ViewState:
    """Persisted UI view state: active filters, sort, column order/widths,
    scroll position. Pure data; the UI applies it."""
    filters: tuple[str, ...] = ()
    sort_column: str | None = None
    sort_descending: bool = False
    column_order: tuple[str, ...] = ()


@dataclass(slots=True)
class Session:
    """The working-state aggregate. Mutable: the fix_journal grows as commands are
    committed. Serializable to JSON for save/restore and write-ahead journaling."""
    session_id: str
    source_ref: SourceRef
    parse_options: ParseOptions
    active_schema: Schema | None = None
    active_profile: str | None = None          # enabled rule set / options profile
    fix_journal: list[CellEdit] = field(default_factory=list)
    view_state: ViewState = field(default_factory=ViewState)
    schema_version: int = 1                     # session serialization format version

    def record(self, edits: "Iterable[CellEdit]") -> None:
        """Append committed edits to the journal (called on each committed
        transaction; the journal is what crash recovery replays)."""
        ...
```

**Invariants:**

- `session_id` is unique and stable for the session's lifetime.
- `source_ref` references the file; the file is never written to as part of a session.
- The `fix_journal` is **append-only at commit time** and is the source of truth replayed during crash recovery (write-ahead journaling, atomic temp+rename — see [08-crash-recovery.md](08-crash-recovery.md)).
- `active_schema`, `view_state`, `parse_options` round-trip losslessly through serialization (`schema_version` guards format evolution).

---

## 15. Domain exceptions

Typed exceptions live in `domain/errors.py`. They are pure (no I/O) and are caught at the service boundary and surfaced as plain-language dialogs (never raw stack traces). See [07-error-handling-and-logging.md](07-error-handling-and-logging.md).

```python
class ImportDoctorError(Exception):
    """Base class for all domain errors. Carries a user-facing message and an
    optional detail string routed to the log only."""
    user_message: str
    detail: str | None

class ParseError(ImportDoctorError): ...
class UnsupportedFormatError(ImportDoctorError): ...
class ValidationError(ImportDoctorError): ...
class SchemaError(ImportDoctorError): ...
class FixError(ImportDoctorError): ...
class ExportError(ImportDoctorError): ...
class PluginError(ImportDoctorError): ...
class SessionError(ImportDoctorError): ...
```

**Convention:** every exception separates a `user_message` (plain language, actionable) from `detail` (technical, log-only). The service boundary maps these to UI dialogs and log entries.

---

## 16. Invariants summary

| Type | Key invariants |
|------|----------------|
| `CellRef` | `row >= 0`; `column` names an existing column; frozen/hashable. |
| `Location` | field population matches `scope`. |
| `Dataset` | unique column names; name-based access; ordered non-overlapping `chunks`; reads thread-safe; source never mutated. |
| `Schema` | unique column names; constraint params valid per kind. |
| `Issue` | non-empty plain-language `message`; `rule_id` registered; suggested fixer paired to rule. |
| `FixCommand` | `apply`∘`revert` is identity; `targets` == changeset refs; deterministic; staging-only. |
| `Changeset` | ≤1 edit per cell; deterministic ordering. |
| `RuleResult` | `0 <= affected_rows <= total_rows`; non-negative counts. |
| `DuplicateGroup` | `>=2` members; representative ∈ members; `0 < confidence <= 1`. |
| `HealthScore` | `overall` and dimensions in `[0,100]`; weighted aggregate. |
| `Session` | unique id; append-only journal at commit; lossless serialization. |

---

## 17. Open questions / future

- **Rich typed values:** `CellValue` is intentionally narrow (str/number/bool/None). Native date/decimal value objects may be added if canonical-string representation proves lossy for some rules.
- **Row identity:** rows are addressed positionally today. A stable row-id concept would make fixes survive row reordering/deletion more robustly (relevant to dedupe merge).
- **Schema relationships:** cross-column / cross-table constraints (e.g., referential checks) are out of MVP scope and would extend `Schema`.
- **Changeset compaction:** very large bulk operations may need a compact run-length representation of edits rather than per-cell `CellEdit`s.
