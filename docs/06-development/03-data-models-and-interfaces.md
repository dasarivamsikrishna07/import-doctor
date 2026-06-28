# Data Models & Interfaces — Catalog

**Document:** 06-development/03-data-models-and-interfaces.md
**Status:** Draft v1.0
**Last updated:** 2026-06-28
**Related:** [../02-architecture/02-domain-model.md](../02-architecture/02-domain-model.md), [../02-architecture/03-application-services.md](../02-architecture/03-application-services.md), [../02-architecture/04-dependency-injection.md](../02-architecture/04-dependency-injection.md), [../03-engine/01-rule-engine.md](../03-engine/01-rule-engine.md), [../03-engine/09-parsers.md](../03-engine/09-parsers.md), [../03-engine/10-export-engine.md](../03-engine/10-export-engine.md), [../04-plugins/02-plugin-sdk.md](../04-plugins/02-plugin-sdk.md)

## Purpose

This is the single consolidated reference of **all ports/interfaces and core data contracts** the whole team codes against, expressed as type-hinted Python `Protocol`/`dataclass` stubs with docstrings. The data contracts here are summaries of the canonical definitions in [../02-architecture/02-domain-model.md](../02-architecture/02-domain-model.md); the port definitions here are canonical. Where this document and docs 02/03 overlap, the field-level domain definitions in doc 02 and the service responsibilities in doc 03 govern; this catalog must stay consistent with both.

> **⚠️ Superseded sections (2026-06-28, per the standing "engine docs win" decision).** The
> implemented contracts for several ports are the **richer engine-doc designs**, not the lean
> versions sketched below:
> - **`Parser`** (§4): hybrid form — `sniff(path) -> SniffResult`, `parse(...) -> ParseResult`
>   (see [../03-engine/09-parsers.md](../03-engine/09-parsers.md)).
> - **`Rule`** (§5) and **`Fixer`** (§6): the metadata-based `Rule` (`RuleMetadata`,
>   `RuleScope`, `RuleContext`, `WorkUnit`; `applies_to` + `evaluate(unit, ctx)`) and the
>   propose-based `Fixer` (`can_fix`/`propose`/`propose_bulk` returning `Fix`) defined in
>   `domain/rules/base.py` (see [../03-engine/01-rule-engine.md](../03-engine/01-rule-engine.md)
>   and [../03-engine/06-fix-engine.md](../03-engine/06-fix-engine.md)).
> - **`RuleRegistry`** (§9): enriched with `get`, `metadata`, `by_category`, `by_dimension`.
> - **`Dataset`**: cell access by name **or** index (`ColumnRef`).
>
> These sections will be rewritten to the implemented shapes; the engine docs are authoritative
> in the meantime.

## Table of Contents

1. [Conventions](#1-conventions)
2. [Where these types live](#2-where-these-types-live)
3. [Core data contracts (summary)](#3-core-data-contracts-summary)
4. [Port: Parser](#4-port-parser)
5. [Port: Rule](#5-port-rule)
6. [Port: Fixer](#6-port-fixer)
7. [Port: Exporter](#7-port-exporter)
8. [Port: SchemaValidator](#8-port-schemavalidator)
9. [Port: RuleRegistry](#9-port-ruleregistry)
10. [Port: ConfigStore](#10-port-configstore)
11. [Port: SessionStore](#11-port-sessionstore)
12. [Port: Logger](#12-port-logger)
13. [Supporting contracts](#13-supporting-contracts)
14. [Adapter binding summary](#14-adapter-binding-summary)
15. [Versioning & stability](#15-versioning--stability)

---

## 1. Conventions

- All code is Python 3.12+, fully type-hinted (PEP 484/585/604), `mypy --strict` clean.
- Ports are `typing.Protocol`. Many are `@runtime_checkable` to support registry/plugin validation; runtime checks verify method *presence*, not signatures, so static typing remains the real contract.
- Method bodies are elided (`...`). These are **stubs**, not implementations.
- Ports live in `domain/ports.py`; data contracts in `domain/models.py`. Both are **pure** — stdlib + `typing` only (no Qt/pandas/lxml/etc.). See [../02-architecture/01-architecture-overview.md](../02-architecture/01-architecture-overview.md).
- The stable subset re-exported to plugin authors is the **Plugin SDK** ([../04-plugins/02-plugin-sdk.md](../04-plugins/02-plugin-sdk.md)).

Shared aliases used throughout:

```python
from __future__ import annotations
from typing import TypeAlias

CellValue: TypeAlias = str | int | float | bool | None
"""The only cell value types the pure domain knows. Adapters normalize source
values into this set; rich types are represented canonically as str/number."""
```

---

## 2. Where these types live

```
domain/
├── models.py     # Dataset(Protocol), Issue, Fix/FixCommand, Severity, RuleResult,
│                 #   Schema, HealthScore, Session, CellRef, Location, DuplicateGroup,
│                 #   Changeset, ColumnSpec/Type, ParseOptions, ExportOptions, …
├── ports.py      # Parser, Rule, Fixer, Exporter, SchemaValidator, RuleRegistry,
│                 #   ConfigStore, SessionStore, Logger, DatasetFactory
└── errors.py     # ImportDoctorError + typed subclasses
```

---

## 3. Core data contracts (summary)

These are summarized here for quick reference; the authoritative, field-level definitions with invariants are in [../02-architecture/02-domain-model.md](../02-architecture/02-domain-model.md).

| Type | Kind | One-line contract |
|------|------|-------------------|
| `Dataset` | Protocol | Streaming tabular store: `columns`, `n_rows()`, `get/set(row,col)`, `iter_column()`, `chunks(size)`. |
| `ColumnSpec` / `ColumnType` | frozen VO / enum | Column identity (name) + position + inferred type. |
| `DatasetChunk` | frozen VO | A row-window of a `Dataset` for per-chunk processing. |
| `CellRef` | frozen VO | `(row:int, column:str)` precise cell coordinate. |
| `Location` / `LocationScope` | frozen VO / enum | Where an `Issue` applies (cell/column/row/dataset). |
| `Severity` | enum | `ERROR` / `WARNING` / `INFO`. |
| `Issue` | frozen VO | `rule_id, severity, message, location, suggested_fix`. |
| `FixSuggestion` | frozen VO | Hint that a fix exists (`fixer_id, label, preview_value`). |
| `FixCommand` | Protocol | Reversible command: `apply`, `revert`, `to_changeset`, `label`, `targets`. |
| `CellEdit` / `FixType` | frozen VO / enum | Atomic reversible edit `(ref, old_value, new_value, fix_type)`. |
| `Changeset` | frozen VO | Structured before/after for diff/preview. |
| `RuleResult` | frozen VO | Per-rule outcome summary feeding the health score. |
| `DuplicateGroup` / `MatchKind` | frozen VO / enum | A group of duplicate rows + representative + confidence. |
| `HealthScore` / `Dimension` | frozen VO / enum | 0–100 overall + per-dimension breakdown + rule results. |
| `Schema` / `ColumnRule` / `Constraint` | frozen VO | Column contract: type/required/constraints. |
| `Session` / `SourceRef` / `ParseOptions` / `ViewState` | dataclasses | Serializable working state. |
| `ExportOptions` | frozen VO | Output format settings (see [§13](#13-supporting-contracts)). |

---

## 4. Port: Parser

```python
from typing import Protocol, Iterator, runtime_checkable

@runtime_checkable
class Parser(Protocol):
    """Streams a source file into a Dataset. ONE adapter per format lives in
    infrastructure/parsers/. Implementations MUST stream (never load a whole large
    file into memory) and MUST be cancellable by checking the provided token between
    chunks. Format/library specifics (pandas+pyarrow, openpyxl, xlrd, ijson, lxml)
    are confined to the adapter. See ../03-engine/09-parsers.md."""

    @property
    def format_id(self) -> str:
        """Canonical format this parser handles: csv|tsv|xlsx|xls|json|xml."""
        ...

    def can_parse(self, path: str) -> bool:
        """Cheap check (extension + light content sniff) whether this parser can
        handle `path`. Used for format detection."""
        ...

    def sniff(self, path: str) -> "ParseOptions":
        """Detect dialect/delimiter, charset (charset-normalizer), header presence,
        sheet/record path — returning suggested ParseOptions for confirmation."""
        ...

    def parse(
        self,
        path: str,
        options: "ParseOptions",
        sink: "DatasetSink",
        token: "CancellationToken",
        on_progress: "ProgressFn | None" = None,
    ) -> "Dataset":
        """Stream the file in chunks into `sink`, reporting progress and honoring
        cancellation. Returns the populated Dataset. Raises UnsupportedFormatError
        / ParseError (domain) on failure."""
        ...
```

Supporting types for the parser contract:

```python
from typing import Protocol, Callable, Sequence, TypeAlias

ProgressFn: TypeAlias = Callable[[int], None]   # 0..100 or rows processed

class CancellationToken(Protocol):
    def is_cancelled(self) -> bool: ...
    def cancel(self) -> None: ...

class DatasetSink(Protocol):
    """Receives streamed chunks during parsing; backed by the Arrow Dataset store."""
    def begin(self, columns: "Sequence[ColumnSpec]") -> None: ...
    def append_chunk(self, chunk: "DatasetChunk") -> None: ...
    def finish(self) -> "Dataset": ...

class DatasetFactory(Protocol):
    """Creates Dataset sinks/instances (Arrow-backed, with spill/mmap). Injected
    into ImportService; concrete: infrastructure/dataset/ArrowDatasetFactory."""
    def new_sink(self) -> DatasetSink: ...
```

---

## 5. Port: Rule

```python
from typing import Protocol, Iterable, Iterator, Mapping, runtime_checkable
from enum import Enum

class RuleScope(Enum):
    """How a rule reads the dataset — drives the engine's execution plan
    (per-chunk vs. full-pass). See ../03-engine/01-rule-engine.md."""
    CELL = "cell"
    COLUMN = "column"
    ROW = "row"
    CROSS_ROW = "cross_row"   # e.g. duplicates — needs full pass / accumulation
    DATASET = "dataset"

@runtime_checkable
class Rule(Protocol):
    """An independent, declarative detector that emits Issues. Built-in rules
    self-register via @register; plugin rules register via entry points. A Rule is
    paired to a Fixer by `rule_id`. Rules are configurable via `params` and can be
    enabled/disabled per session/profile."""

    @property
    def rule_id(self) -> str:
        """Stable unique id; also the pairing key to a Fixer."""
        ...

    @property
    def scope(self) -> RuleScope:
        """Execution scope used by the engine planner."""
        ...

    @property
    def default_severity(self) -> "Severity":
        ...

    def description(self) -> str:
        """Plain-language explanation shown in rule settings."""
        ...

    def configure(self, params: Mapping[str, object]) -> "Rule":
        """Return a configured copy of this rule (immutable config). Unknown/invalid
        params raise ValidationError (domain)."""
        ...

    def evaluate_chunk(self, chunk: "DatasetChunk") -> Iterator["Issue"]:
        """Emit issues for a single chunk (CELL/COLUMN/ROW-scoped rules). For
        CROSS_ROW/DATASET rules this may instead accumulate state — see
        `evaluate_dataset`."""
        ...

    def evaluate_dataset(self, dataset: "Dataset") -> Iterator["Issue"]:
        """Full-pass evaluation for rules that need the whole dataset (duplicates,
        uniqueness). The engine calls exactly one of evaluate_chunk/evaluate_dataset
        per rule according to `scope`."""
        ...
```

---

## 6. Port: Fixer

```python
from typing import Protocol, Sequence, runtime_checkable

@runtime_checkable
class Fixer(Protocol):
    """Produces reversible FixCommands for the issues of its paired Rule. A Fixer is
    paired to a Rule by rule_id. Fixers NEVER mutate the source file; FixCommands
    mutate only the in-memory staging layer (see ../03-engine/06-fix-engine.md)."""

    @property
    def fixer_id(self) -> str: ...

    @property
    def rule_id(self) -> str:
        """The Rule this fixer repairs (pairing key)."""
        ...

    def can_fix(self, issue: "Issue") -> bool:
        """Whether this fixer can produce a command for the given issue."""
        ...

    def build_command(
        self, dataset: "Dataset", issue: "Issue"
    ) -> "FixCommand":
        """Build a single reversible command for one issue (not yet applied)."""
        ...

    def build_bulk_command(
        self, dataset: "Dataset", issues: "Sequence[Issue]"
    ) -> "FixCommand":
        """Build ONE command wrapping edits for all given issues = one undoable
        transaction (used by bulk-fix / Fix All)."""
        ...
```

---

## 7. Port: Exporter

```python
from typing import Protocol, runtime_checkable

@runtime_checkable
class Exporter(Protocol):
    """Streams a Dataset to an output file in one format. One adapter per format in
    infrastructure/exporters/. Streaming for large output; atomic write
    (temp + rename) is handled by ExportService. See ../03-engine/10-export-engine.md."""

    @property
    def format_id(self) -> str:
        """csv|tsv|xlsx|json|xml."""
        ...

    def export(
        self,
        dataset: "Dataset",
        path: str,
        options: "ExportOptions",
        token: "CancellationToken",
        on_progress: "ProgressFn | None" = None,
    ) -> None:
        """Stream `dataset` to `path` honoring `options`, progress, and cancellation.
        Raises ExportError (domain) on failure."""
        ...
```

---

## 8. Port: SchemaValidator

```python
from typing import Protocol, Iterator, runtime_checkable

@runtime_checkable
class SchemaValidator(Protocol):
    """Validates a Dataset against a Schema, emitting typed Issues. Also infers a
    draft Schema from a sample. Concrete: DefaultSchemaValidator.
    See ../03-engine/04-schema-validation.md."""

    def validate(
        self, dataset: "Dataset", schema: "Schema"
    ) -> Iterator["Issue"]:
        """Stream issues for type mismatches, missing required columns, and failed
        constraints (regex/range/enum/unique/format)."""
        ...

    def infer(self, sample: "Dataset", name: str = "draft") -> "Schema":
        """Infer a DRAFT schema (types, required, simple constraints) from a sample
        for the user to review/edit."""
        ...
```

---

## 9. Port: RuleRegistry

```python
from typing import Protocol, Mapping, Sequence, runtime_checkable

@runtime_checkable
class RuleRegistry(Protocol):
    """Central registry of rules, fixers, parsers, exporters, and schemas. Built-ins
    self-register via the @register decorator at import time; plugins register at
    runtime via PluginService. Services resolve capabilities here uniformly,
    regardless of origin (built-in vs plugin)."""

    # registration (used by @register and PluginService)
    def register_rule(self, rule: "Rule") -> None: ...
    def register_fixer(self, fixer: "Fixer") -> None: ...
    def register_parser(self, parser: "Parser") -> None: ...
    def register_exporter(self, exporter: "Exporter") -> None: ...
    def register_schema(self, schema: "Schema") -> None: ...

    # lookup
    def rule(self, rule_id: str) -> "Rule | None": ...
    def fixer_for(self, rule_id: str) -> "Fixer | None":
        """The Fixer paired to a rule_id, if any."""
        ...
    def parser_for(self, format_id: str) -> "Parser | None": ...
    def exporter_for(self, format_id: str) -> "Exporter | None": ...

    # enumeration / profiles
    def all_rules(self) -> "Sequence[Rule]": ...
    def rules_for(self, profile: str | None = None) -> "Sequence[Rule]":
        """The enabled, configured rules for a profile (enabled set + params come
        from ConfigStore)."""
        ...
    def all_parsers(self) -> "Mapping[str, Parser]": ...
    def all_exporters(self) -> "Mapping[str, Exporter]": ...
```

The `@register` decorator (illustrative) used by built-ins:

```python
def register(target=None):
    """Class/instance decorator that adds a rule/fixer/parser/exporter/schema to the
    process-wide registry at import time. The concrete registry binding is provided
    by the composition root; the decorator enqueues registrations resolved during
    build()."""
    ...
```

---

## 10. Port: ConfigStore

```python
from typing import Protocol, runtime_checkable

@runtime_checkable
class ConfigStore(Protocol):
    """Typed, persistent preferences. Concrete: QSettingsConfigStore (QSettings-
    backed). Stores window geometry, theme, recent files/sessions, last export
    settings, enabled plugins, shortcuts, rule profiles. See ../02-architecture/10-configuration.md."""

    def get_str(self, key: str, default: str = "") -> str: ...
    def get_int(self, key: str, default: int = 0) -> int: ...
    def get_float(self, key: str, default: float = 0.0) -> float: ...
    def get_bool(self, key: str, default: bool = False) -> bool: ...
    def get_json(self, key: str, default: object = None) -> object:
        """Get a JSON-serializable structured value (lists/dicts)."""
        ...

    def set(self, key: str, value: object) -> None: ...
    def remove(self, key: str) -> None: ...
    def contains(self, key: str) -> bool: ...
    def keys(self, prefix: str = "") -> "tuple[str, ...]": ...
    def sync(self) -> None:
        """Flush pending writes to the backing store."""
        ...
```

---

## 11. Port: SessionStore

```python
from typing import Protocol, runtime_checkable

@runtime_checkable
class SessionStore(Protocol):
    """Persists/restores Sessions and maintains the write-ahead autosave journal for
    crash recovery. Writes are atomic (temp + rename). Concrete: FileSessionStore
    (JSON). See ../02-architecture/09-session-management.md and ../02-architecture/08-crash-recovery.md."""

    def save(self, session: "Session", path: str) -> None:
        """Serialize a Session to `path` atomically (temp + rename)."""
        ...
    def load(self, path: str) -> "Session":
        """Deserialize a Session; raises SessionError on incompatible/corrupt data."""
        ...

    # autosave / write-ahead journaling
    def autosave(self, session: "Session") -> None:
        """Flush Session + fix journal to the autosave file in the user-data dir
        (called per committed transaction and on a timer). Atomic."""
        ...
    def has_recovery(self) -> bool:
        """True if an autosave from an abnormal exit is present."""
        ...
    def load_recovery(self) -> "Session | None":
        """Load the recoverable Session, if any, for restore-prompt."""
        ...
    def clear_recovery(self) -> None:
        """Discard the autosave (after clean save/close or declined restore)."""
        ...

    def list_recent(self) -> "tuple[SourceRef, ...]": ...
```

---

## 12. Port: Logger

```python
from typing import Protocol, runtime_checkable

@runtime_checkable
class Logger(Protocol):
    """Structured, leveled logging. Concrete: RotatingFileLogger (stdlib logging,
    rotating file handler under the OS user-data/log dir). NO telemetry / NO network
    by default — logs and crash reports are LOCAL ONLY (privacy guarantee). Context
    is passed as keyword fields. See ../02-architecture/07-error-handling-and-logging.md."""

    def debug(self, event: str, **context: object) -> None: ...
    def info(self, event: str, **context: object) -> None: ...
    def warning(self, event: str, **context: object) -> None: ...
    def error(self, event: str, **context: object) -> None: ...
    def exception(self, event: str, **context: object) -> None:
        """Log at ERROR with the active exception's traceback (to file only)."""
        ...
    def child(self, **context: object) -> "Logger":
        """Return a logger that binds additional context to every record (e.g.
        session_id)."""
        ...
    def close(self) -> None:
        """Flush and close handlers (called at shutdown)."""
        ...
```

---

## 13. Supporting contracts

Contracts referenced by ports/services that are not full domain entities:

```python
from dataclasses import dataclass, field
from typing import Mapping

@dataclass(frozen=True, slots=True)
class ExportOptions:
    """Output settings honored by Exporters / ExportService."""
    encoding: str = "utf-8"
    delimiter: str | None = None          # CSV/TSV
    sheet_name: str | None = None         # XLSX
    json_shape: str = "records"           # records | lines | object
    xml_root: str | None = None           # XML element mapping
    xml_record: str | None = None
    include_change_log: bool = False
    extra: Mapping[str, object] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class PluginInfo:
    """Result of plugin discovery (from plugin.toml). See ../04-plugins/."""
    plugin_id: str
    name: str
    version: str
    api_version: str
    entry_points: tuple[str, ...]
    permissions: tuple[str, ...]          # e.g. ("filesystem",) — network blocked by default
    enabled: bool = True
    error: str | None = None              # set if load failed (isolated)
```

The `Task` / `CancellationToken` / `ServiceError` / `Result` contracts used by the application layer are defined in [../02-architecture/03-application-services.md](../02-architecture/03-application-services.md); `CancellationToken` and `DatasetSink`/`DatasetFactory` used by parsers are defined in [§4](#4-port-parser).

---

## 14. Adapter binding summary

How each port is bound to its concrete adapter in the composition root (full pattern in [../02-architecture/04-dependency-injection.md](../02-architecture/04-dependency-injection.md)):

| Port | Concrete adapter | Module |
|------|------------------|--------|
| `Parser` (×format) | `CsvParser`, `XlsxParser`, `XlsParser`, `JsonParser`, `XmlParser` | `infrastructure/parsers/` |
| `Exporter` (×format) | `CsvExporter`, `XlsxExporter`, `JsonExporter`, `XmlExporter` | `infrastructure/exporters/` |
| `SchemaValidator` | `DefaultSchemaValidator` | `infrastructure/schema/` |
| `RuleRegistry` | `InMemoryRuleRegistry` | `infrastructure/registry/` |
| `ConfigStore` | `QSettingsConfigStore` | `infrastructure/config/` |
| `SessionStore` | `FileSessionStore` | `infrastructure/session/` |
| `Logger` | `RotatingFileLogger` | `infrastructure/logging/` |
| `DatasetFactory` / `DatasetSink` / `Dataset` | `ArrowDatasetFactory` / Arrow-backed `Dataset` | `infrastructure/dataset/` |

---

## 15. Versioning & stability

- **Domain contracts** (`models.py`, `ports.py`) are the most stable surface in the codebase. Changes are reviewed against impact on every adapter and service.
- **Plugin-facing subset** is versioned via `api_version` and re-exported through the SDK ([../04-plugins/02-plugin-sdk.md](../04-plugins/02-plugin-sdk.md)). A plugin declares the `api_version` it targets in `plugin.toml`; `PluginService` checks compatibility before loading. Breaking changes bump the major `api_version`.
- **Serialization formats** (`Session`, `Schema`) carry a `version`/`schema_version` field for forward/backward migration; loaders must handle older versions gracefully (raise `SessionError`/`SchemaError` only when truly incompatible).
- This catalog must be updated in lockstep with [../02-architecture/02-domain-model.md](../02-architecture/02-domain-model.md) and [../02-architecture/03-application-services.md](../02-architecture/03-application-services.md); CI's import-lint and `mypy --strict` guard structural consistency.
