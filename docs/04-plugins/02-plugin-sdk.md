# Plugin SDK

**Document:** 04-plugins/02-plugin-sdk.md
**Status:** Draft v1.0
**Last updated:** 2026-06-28
**Related:** [01-plugin-architecture.md](01-plugin-architecture.md), [03-plugin-lifecycle-and-security.md](03-plugin-lifecycle-and-security.md), [04-example-plugins.md](04-example-plugins.md), [../02-architecture/02-domain-model.md](../02-architecture/02-domain-model.md), [../03-engine/01-rule-engine.md](../03-engine/01-rule-engine.md), [../03-engine/06-fix-engine.md](../03-engine/06-fix-engine.md), [../03-engine/09-parsers.md](../03-engine/09-parsers.md), [../03-engine/10-export-engine.md](../03-engine/10-export-engine.md)

## Purpose

This document defines the **Plugin SDK** — the versioned, stable public API that third-party authors import to build Import Doctor plugins. It specifies what is stable versus internal, how the SDK and `api_version` are versioned, the four base classes (`BaseRule`, `BaseFixer`, `BaseParser`, `BaseExporter`), helper utilities, the `plugin.toml` manifest schema, how to package a plugin, and a fully annotated "hello world" rule plugin. It complements [01-plugin-architecture.md](01-plugin-architecture.md) (how plugins are discovered/registered) and [03-plugin-lifecycle-and-security.md](03-plugin-lifecycle-and-security.md) (lifecycle/permissions).

---

## Table of contents

1. [What the SDK is](#1-what-the-sdk-is)
2. [Stable vs internal API surface](#2-stable-vs-internal-api-surface)
3. [Versioning the SDK and api_version](#3-versioning-the-sdk-and-api_version)
4. [Public types re-exported by the SDK](#4-public-types-re-exported-by-the-sdk)
5. [Base classes](#5-base-classes)
6. [Helper utilities](#6-helper-utilities)
7. [The plugin.toml manifest schema](#7-the-plugintoml-manifest-schema)
8. [Packaging a plugin](#8-packaging-a-plugin)
9. [Hello-world rule plugin walkthrough](#9-hello-world-rule-plugin-walkthrough)
10. [Compatibility and deprecation policy](#10-compatibility-and-deprecation-policy)
11. [Open questions / Future](#11-open-questions--future)

---

## 1. What the SDK is

The SDK is a **separately versioned Python package**, `importdoctor-sdk`, importable as `importdoctor.sdk`. It is a thin, curated façade that re-exports the stable subset of the domain ports and value types plus author-friendly base classes and helpers. Plugin authors depend **only** on this package, never on the application's internal modules (`application/`, `infrastructure/`, or the un-façaded `domain/`).

```
 plugin code  ──imports──►  importdoctor.sdk  (stable façade)
                                   │ re-exports / wraps
                                   ▼
                          domain/ports.py  +  domain value types
```

Why a dedicated package:

- It decouples the plugin contract from the application's release cadence. The app can refactor internals freely as long as the SDK façade is preserved.
- It gives authors a small, documented import surface and a single version number (`api_version`) to target.
- It lets the host enforce compatibility (see [01 §6](01-plugin-architecture.md) and [§3](#3-versioning-the-sdk-and-api_version)).

The SDK ships pure-Python and **imports nothing heavy** by default — consistent with the domain-purity rule. Authors who want pandas/pyarrow bring their own dependency; the `Dataset` abstraction they receive hides the backing store.

---

## 2. Stable vs internal API surface

Everything importable from `importdoctor.sdk` (and listed in its `__all__`) is **stable** and governed by the SemVer policy in [§3](#3-versioning-the-sdk-and-api_version). Everything else is **internal** and may change without notice.

| Stable (in `importdoctor.sdk.__all__`) | Internal (do NOT import) |
| --- | --- |
| Base classes: `BaseRule`, `BaseFixer`, `BaseParser`, `BaseExporter` | Anything under `application.*`, `infrastructure.*` |
| Ports (as `Protocol`s): `Rule`, `Fixer`, `Parser`, `Exporter`, `SchemaValidator` | The concrete `RuleRegistry` implementation |
| Value types: `Dataset`, `Issue`, `Fix`, `FixCommand`, `Severity`, `RuleResult`, `Schema`, `Column`, `Location`, `HealthScore` | `PluginManager`, isolation/quarantine internals |
| Context objects: `RuleContext`, `FixContext`, `ParseContext`, `ExportContext`, `Capabilities`, `CancelToken` | Qt / PySide6 anything (plugins are headless) |
| Helpers: `register`, `param`, `text`, `cells`, `version` (see [§6](#6-helper-utilities)) | The pending-registration mechanism |
| Exceptions: `PluginError`, `ParseError`, `ValidationError`, `UnsupportedFormatError` | Logging handler/config internals |
| Constants: `SDK_VERSION`, `API_VERSION` | — |

Rules of thumb for authors:

- If it is not reachable via `from importdoctor.sdk import ...`, treat it as private.
- Never `import importdoctor.infrastructure...` — it is not part of the contract and is not even guaranteed to be importable in a packaged build.
- Do **not** import Qt. Plugins are headless logic; the host renders results.

---

## 3. Versioning the SDK and api_version

There are two version numbers and they move together:

| Identifier | Meaning |
| --- | --- |
| `SDK_VERSION` | Full SemVer of the `importdoctor-sdk` package (MAJOR.MINOR.PATCH). |
| `API_VERSION` | The contract version a plugin targets, equal to `MAJOR.MINOR` of the SDK. This is what goes in `plugin.toml`'s `api_version`. |

Compatibility is decided on `MAJOR.MINOR` (PATCH ignored), exactly as specified in [01-plugin-architecture.md §6](01-plugin-architecture.md).

What changes which number:

| Change | Bump |
| --- | --- |
| Remove/rename a public symbol; change a method signature incompatibly; change semantics in a breaking way | **MAJOR** |
| Add a new base class, method, helper, port, or optional parameter (backward compatible) | **MINOR** |
| Bug fix, docstring, internal refactor with no contract change | **PATCH** |

Consequences (see compat table in [01 §6](01-plugin-architecture.md)):

- A plugin built for `api_version = "1.2"` runs on hosts with SDK `1.2.x`, `1.3.x`, ... (`1.MINOR ≥ 2`), but **not** on `1.1.x` (host too old → "needs newer Import Doctor") and **not** on `2.x` (breaking → "incompatible").
- The host always ships exactly one SDK/`API_VERSION`. Multiple SDK majors are not loaded simultaneously.

Authors should target the **lowest** `api_version` that has the features they need, to maximize the set of hosts they run on.

---

## 4. Public types re-exported by the SDK

These come from the domain model (see [../02-architecture/02-domain-model.md](../02-architecture/02-domain-model.md)) and are the data plugins read and produce.

```python
# importdoctor.sdk  (re-exported; illustrative shapes)

class Dataset(Protocol):
    columns: "Sequence[Column]"
    def n_rows(self) -> int: ...
    def get(self, row: int, col: int) -> object: ...
    def set(self, row: int, col: int, value: object) -> None: ...      # staging only
    def iter_column(self, col: int) -> "Iterator[object]": ...
    def chunks(self, size: int) -> "Iterator[DatasetChunk]": ...        # streaming

@dataclass(frozen=True)
class Column:
    index: int
    name: str
    inferred_type: "TypeHint"

@dataclass(frozen=True)
class Location:               # where an issue/fix applies
    row: int | None
    col: int | None
    column_name: str | None

class Severity(Enum):
    ERROR = "error"; WARNING = "warning"; INFO = "info"

@dataclass(frozen=True)
class Issue:
    rule_id: str
    severity: Severity
    message: str                 # plain language, user-facing
    location: Location
    suggested_fix: "Fix | None" = None

@dataclass(frozen=True)
class Fix:                       # a proposed change (data, not yet applied)
    rule_id: str
    location: Location
    old_value: object
    new_value: object
    label: str

class FixCommand(Protocol):      # the reversible, executable form
    label: str
    def apply(self) -> None: ...
    def revert(self) -> None: ...
```

Key contracts:

- `Dataset.set` writes to the **staging layer**, never the source file (see [../03-engine/06-fix-engine.md](../03-engine/06-fix-engine.md)). Original input is immutable.
- `Issue.message` must be plain, actionable language (no stack traces, no rule jargon).
- A `Fix` produced by a rule is a *suggestion*; the paired `Fixer` turns matching issues into `FixCommand`s the host can apply/undo.

---

## 5. Base classes

The base classes provide sensible defaults (id wiring, parameter access, no-op lifecycle hooks) so authors override only what they need. Each implements the corresponding port.

### 5.1 BaseRule (`importdoctor.rules`)

```python
class BaseRule:
    rule_id: ClassVar[str]                 # globally unique, namespaced e.g. "acme.iban.format"
    api_version: ClassVar[str] = API_VERSION
    title: ClassVar[str] = ""              # short UI label
    description: ClassVar[str] = ""
    scope: ClassVar["RuleScope"] = RuleScope.CELL   # CELL/COLUMN/ROW/CROSS_ROW/DATASET
    default_severity: ClassVar[Severity] = Severity.WARNING

    def configure(self, ctx: RuleContext) -> None: ...        # optional: validate params once
    def evaluate(self, dataset: Dataset, ctx: RuleContext) -> "Iterable[Issue]": ...   # required
    def supports_chunked(self) -> bool: return self.scope in (RuleScope.CELL, RuleScope.COLUMN, RuleScope.ROW)
```

- `scope` lets the engine plan execution: per-chunk vs full-pass (see [../03-engine/01-rule-engine.md](../03-engine/01-rule-engine.md)).
- `evaluate` should **yield** issues (generator) so the engine can stream issue batches to the UI and honor `ctx.cancel` between yields.
- Determinism is required (ADR-001): same dataset + params → same issues.

### 5.2 BaseFixer (`importdoctor.fixers`)

```python
class BaseFixer:
    rule_id: ClassVar[str]                 # MUST match the paired rule's rule_id
    api_version: ClassVar[str] = API_VERSION
    bulk_capable: ClassVar[bool] = True

    def can_fix(self, issue: Issue) -> bool: ...
    def build(self, issue: Issue, dataset: Dataset, ctx: FixContext) -> "FixCommand": ...
    # default bulk: build one command per matching issue, grouped into one transaction by host
```

- Pairing is by `rule_id` (see [01 §4](01-plugin-architecture.md)). A fixer with no matching rule is loadable but inert.
- `build` returns a reversible `FixCommand`; the host owns undo/redo stacks (see [../03-engine/07-undo-redo.md](../03-engine/07-undo-redo.md)). The fixer must not mutate the dataset directly — it constructs the command.

### 5.3 BaseParser (`importdoctor.parsers`)

```python
class BaseParser:
    parser_id: ClassVar[str]
    api_version: ClassVar[str] = API_VERSION
    formats: ClassVar["tuple[str, ...]"] = ()     # extensions / mime hints, e.g. ("parquet",)

    def sniff(self, sample: bytes, hint: "FormatHint") -> "Confidence": ...   # 0..1
    def parse(self, source: "SourceRef", ctx: ParseContext) -> "Iterator[DatasetChunk]": ...
```

- `parse` must **stream** chunks (never load whole large files), honor `ctx.cancel`, and report progress via `ctx`. See [../03-engine/06-large-file-streaming.md](../02-architecture/06-large-file-streaming.md) and [../03-engine/09-parsers.md](../03-engine/09-parsers.md).
- File access goes through `ctx.capabilities` (permission-gated; see security doc).

### 5.4 BaseExporter (`importdoctor.exporters`)

```python
class BaseExporter:
    exporter_id: ClassVar[str]
    api_version: ClassVar[str] = API_VERSION
    fmt: ClassVar[str] = ""                # e.g. "parquet", "sql"
    options_schema: ClassVar["OptionsSchema | None"] = None   # declares export options for UI

    def export(self, dataset: Dataset, dest: "DestRef", options: "Mapping[str, object]", ctx: ExportContext) -> None: ...
```

- Must **stream** output for large datasets and honor cancellation. See [../03-engine/10-export-engine.md](../03-engine/10-export-engine.md).
- Writes only to user-chosen destinations via `ctx.capabilities` (declared filesystem permission).

### 5.5 Schema packs (`importdoctor.schemas`)

Schema packs do not need a base *class*; they expose a provider that returns one or more `Schema` objects:

```python
class SchemaProvider(Protocol):
    schema_id: ClassVar[str]
    def schemas(self) -> "Sequence[Schema]": ...   # column name, type, required, constraints
```

`Schema`/constraint shapes are defined in [../03-engine/04-schema-validation.md](../03-engine/04-schema-validation.md). A pack is pure data + light validation logic; it ships predefined schemas for a domain (see [04-example-plugins.md §e](04-example-plugins.md)).

---

## 6. Helper utilities

The SDK provides small, dependency-free helpers so authors don't reinvent common code.

| Helper | Purpose |
| --- | --- |
| `register.rule/fixer/parser/exporter/schema` | Decorator used by **built-ins**; available to plugins but normally unnecessary (entry points are the discovery path for third parties). |
| `param(name, type, *, default, choices, validator)` | Declares a configurable parameter for a rule/exporter; the host renders it and validates input before `configure`. |
| `text.normalize / text.fold_case / text.strip_accents` | Common string normalization (offline, deterministic). |
| `cells.is_blank / cells.coerce / cells.as_str` | Null/blank handling and safe coercion consistent with the engine. |
| `version.parse / version.compatible` | SemVer parsing matching the host's compat logic. |
| `make_fix(issue, new_value, label)` | Builds a standard cell-replacement `FixCommand` against the staging layer (covers the common fixer case). |
| `result.Ok / result.Err` | Lightweight result type used by guarded boundaries. |

```python
# parameter declaration example
class IbanFormatRule(BaseRule):
    rule_id = "acme.iban.format"
    column = param("column", str, default="iban")
    strict = param("strict", bool, default=True, validator=None)
```

Helpers never perform network I/O. Any capability that *could* touch the filesystem is obtained from the per-invocation context (`ctx.capabilities`), not from a helper, so permissions are always enforced.

---

## 7. The plugin.toml manifest schema

Every third-party plugin ships a `plugin.toml` at its package root (also referenced from packaging metadata so the host can locate it). It is the declarative contract the host validates before loading (see lifecycle in [03-plugin-lifecycle-and-security.md](03-plugin-lifecycle-and-security.md)).

### 7.1 Fields

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `id` | string | yes | Globally unique reverse-DNS id, e.g. `com.acme.iban`. Used for config keys, trust, quarantine. |
| `name` | string | yes | Human-readable display name. |
| `version` | string | yes | Plugin's own SemVer. |
| `api_version` | string | yes | SDK contract targeted (`MAJOR.MINOR`). Drives compat (see [§3](#3-versioning-the-sdk-and-api_version)). |
| `author` | string | yes | Author / publisher name. |
| `description` | string | yes | One- or two-sentence summary shown in Plugin Manager. |
| `homepage` | string | no | URL (informational only; not fetched). |
| `license` | string | no | SPDX id. |
| `[entrypoints]` | table | yes | Maps each contributed component to its `group` and `object` path. Mirrors the `pyproject.toml` entry points; used for display and validation. |
| `[permissions]` | table | yes | Declared capabilities. **Defaults deny.** See [§7.3](#73-permissions-block). |
| `[parameters]` | table | no | Optional documentation of configurable params (the authoritative declaration is `param(...)` in code). |

### 7.2 Full example

```toml
# plugin.toml
id          = "com.acme.iban"
name        = "ACME IBAN Validator"
version     = "1.3.0"
api_version = "1.2"
author      = "ACME Data Tools"
description = "Validates and normalizes IBAN bank account numbers (ISO 13616)."
homepage    = "https://example.com/iban"     # informational only
license     = "MIT"

[entrypoints]
rules    = [{ name = "iban_format", object = "id_iban.rule:IbanFormatRule" }]
fixers   = [{ name = "iban_format", object = "id_iban.fixer:IbanFixer" }]
schemas  = [{ name = "sepa_iban",   object = "id_iban.schema:SepaIbanPack" }]

[permissions]
network    = false          # offline guarantee: network denied (the default)
filesystem = "none"         # "none" | "read:<scope>" | "write:<scope>"
# This plugin is pure-compute: no fs, no net. Nothing to prompt for.
```

A parser/exporter example that needs to read/write the user's chosen file:

```toml
[permissions]
network    = false
filesystem = "selected"     # may read/write ONLY the file(s) the user picks in the dialog
```

### 7.3 Permissions block

| Key | Allowed values | Meaning |
| --- | --- | --- |
| `network` | `false` (default) / `true` | `true` requires an explicit trust prompt; refused if the host is in offline-locked mode. Core blocks network by default. |
| `filesystem` | `"none"` (default) / `"selected"` / `"read:<path-scope>"` / `"write:<path-scope>"` | `"selected"` limits access to files the user explicitly chooses; broader scopes require a trust prompt. |

The manifest only *declares* intent; enforcement and the trust-prompt flow are specified in [03-plugin-lifecycle-and-security.md](03-plugin-lifecycle-and-security.md). A plugin that tries to do something it did not declare is blocked and quarantined.

---

## 8. Packaging a plugin

A plugin is an ordinary installable Python distribution that (1) declares entry points in the five `importdoctor.*` groups and (2) ships `plugin.toml`.

### 8.1 Layout

```
acme-iban/
├── pyproject.toml
├── plugin.toml
├── README.md
└── src/
    └── id_iban/
        ├── __init__.py
        ├── rule.py        # IbanFormatRule(BaseRule)
        ├── fixer.py       # IbanFixer(BaseFixer)
        └── schema.py      # SepaIbanPack(SchemaProvider)
```

### 8.2 pyproject.toml

```toml
[project]
name = "acme-iban"
version = "1.3.0"
requires-python = ">=3.12"
dependencies = ["importdoctor-sdk>=1.2,<2"]   # depend ONLY on the SDK
description = "IBAN validation/normalization plugin for Import Doctor"

[project.entry-points."importdoctor.rules"]
iban_format = "id_iban.rule:IbanFormatRule"

[project.entry-points."importdoctor.fixers"]
iban_format = "id_iban.fixer:IbanFixer"

[project.entry-points."importdoctor.schemas"]
sepa_iban = "id_iban.schema:SepaIbanPack"

# Ship plugin.toml inside the package data so the host can read the manifest
[tool.setuptools.package-data]
id_iban = ["../plugin.toml"]
```

Notes:

- Pin the SDK range to a single MAJOR (`>=1.2,<2`) so pip never installs a breaking SDK.
- The entry-point `name` should match the `plugin.toml` `[entrypoints]` name for clarity; the host cross-checks them during manifest validation.
- Install into the same environment as Import Doctor (a packaged build documents its plugin install location and a "Install plugin…" affordance in the Plugin Manager — see lifecycle doc).

### 8.3 How the host finds it

At startup the PluginManager calls `importlib.metadata.entry_points(group="importdoctor.*")` (see [01 §3.2](01-plugin-architecture.md)), reads each distribution's `plugin.toml`, validates, checks compat, and (if enabled + trusted) loads and registers it.

---

## 9. Hello-world rule plugin walkthrough

A minimal plugin that flags blank values in a required column. This is **pseudocode/signatures**, not a full app.

### 9.1 The rule

```python
# src/id_hello/rule.py
from importdoctor.sdk import (
    BaseRule, RuleContext, RuleScope, Dataset, Issue, Severity, Location,
    Fix, param, cells,
)

class RequiredNotBlankRule(BaseRule):
    rule_id = "com.acme.hello.required_not_blank"   # 1) unique, reverse-DNS namespaced
    title = "Required column must not be blank"
    description = "Flags empty cells in a column the user marks as required."
    scope = RuleScope.CELL                           # 2) cell-level → engine can run per chunk
    default_severity = Severity.ERROR

    column = param("column", str)                    # 3) configurable parameter (required)

    def configure(self, ctx: RuleContext) -> None:   # 4) validate params once before the run
        if not self.column.get(ctx):
            raise ValueError("parameter 'column' is required")

    def evaluate(self, dataset: Dataset, ctx: RuleContext):   # 5) stream issues
        col = _index_of(dataset, self.column.get(ctx))
        for row in range(dataset.n_rows()):
            ctx.cancel.raise_if_cancelled()          # 6) cooperative cancellation
            value = dataset.get(row, col)
            if cells.is_blank(value):                # 7) deterministic check
                yield Issue(
                    rule_id=self.rule_id,
                    severity=self.default_severity,
                    message=f"'{dataset.columns[col].name}' is required but empty.",
                    location=Location(row=row, col=col, column_name=dataset.columns[col].name),
                    suggested_fix=None,               # 8) no auto-fix for "missing required"
                )
```

### 9.2 The manifest

```toml
# plugin.toml
id          = "com.acme.hello"
name        = "Hello: Required-Not-Blank"
version     = "0.1.0"
api_version = "1.2"
author      = "ACME Data Tools"
description = "Example rule that flags blank cells in a required column."

[entrypoints]
rules = [{ name = "required_not_blank", object = "id_hello.rule:RequiredNotBlankRule" }]

[permissions]
network    = false      # pure compute
filesystem = "none"
```

### 9.3 The packaging hook

```toml
# pyproject.toml (excerpt)
[project]
name = "acme-hello"
version = "0.1.0"
requires-python = ">=3.12"
dependencies = ["importdoctor-sdk>=1.2,<2"]

[project.entry-points."importdoctor.rules"]
required_not_blank = "id_hello.rule:RequiredNotBlankRule"
```

### 9.4 What happens at runtime

1. `pip install acme-hello` into the Import Doctor environment.
2. On next launch the host scans `importdoctor.rules`, finds `required_not_blank`, reads `plugin.toml`.
3. Manifest validates; `api_version 1.2` is compatible with the host SDK; permissions are empty (no prompt).
4. The host loads the class, builds a factory, and calls `RuleRegistry.add_rule("com.acme.hello.required_not_blank", factory, CompMeta(source="plugin", ...))`.
5. The rule appears in the rule list, can be enabled per profile, and the engine runs it inside the per-invocation isolation guard.

Because the rule yields, runs deterministically, declares no permissions, and touches only staging via the host, it satisfies every locked constraint (offline, deterministic, isolated).

---

## 10. Compatibility and deprecation policy

- **No silent breaks.** A symbol removed or changed incompatibly only ships in a new SDK MAJOR.
- **Deprecation window.** A symbol is marked deprecated (runtime `DeprecationWarning` routed to the plugin-scoped logger) for at least one MINOR before any MAJOR removes it.
- **Additive by default.** New capabilities arrive as new optional methods/params or new base classes, bumping MINOR, so older plugins keep working.
- **Host advertises support.** The host exposes `API_VERSION` so the Plugin Manager can explain *why* a plugin is incompatible and what version of Import Doctor or the plugin is needed.
- **One SDK per host.** The application bundles exactly one SDK; plugins are validated against it (see [01 §6](01-plugin-architecture.md)).

---

## 11. Open questions / Future

| Topic | Status |
| --- | --- |
| Typed parameter schema shared between `param(...)` and the UI form generator | Drafting; `options_schema` shown above is the seam. |
| SDK test kit (`importdoctor.sdk.testing`) with fake `Dataset`/contexts for author unit tests | Planned MINOR addition. |
| Capability handle for read-only access to the active `Schema` from a rule | Under consideration. |
| Signed SDK + signed plugins for a verified-publisher trust tier | Future (see security doc). |
| Bundling non-Python assets (lookup tables) with schema packs | Allowed via package-data; conventions to be documented. |

See [04-example-plugins.md](04-example-plugins.md) for fuller worked designs across all five extension points.
