# Application Services

**Document:** 02-architecture/03-application-services.md
**Status:** Draft v1.0
**Last updated:** 2026-06-28
**Related:** [01-architecture-overview.md](01-architecture-overview.md), [02-domain-model.md](02-domain-model.md), [04-dependency-injection.md](04-dependency-injection.md), [05-concurrency-and-threading.md](05-concurrency-and-threading.md), [../06-development/03-data-models-and-interfaces.md](../06-development/03-data-models-and-interfaces.md), [../03-engine/01-rule-engine.md](../03-engine/01-rule-engine.md), [../03-engine/06-fix-engine.md](../03-engine/06-fix-engine.md), [../03-engine/07-undo-redo.md](../03-engine/07-undo-redo.md)

## Purpose

This document specifies the application (use-case) layer: the services that orchestrate domain logic against ports. For each service it gives responsibilities, method signatures, collaborators, and sequence descriptions. It shows the cardinal rule of this layer — **services depend on domain ports, never on infrastructure or the UI** — and how the `TaskManager` keeps heavy work off the Qt main thread.

## Table of Contents

1. [Role of the application layer](#1-role-of-the-application-layer)
2. [Dependency posture: ports, not adapters](#2-dependency-posture-ports-not-adapters)
3. [Common service conventions](#3-common-service-conventions)
4. [Service collaboration map](#4-service-collaboration-map)
5. [TaskManager](#5-taskmanager)
6. [SessionService](#6-sessionservice)
7. [ImportService](#7-importservice)
8. [ValidationService](#8-validationservice)
9. [FixService](#9-fixservice)
10. [SchemaService](#10-schemaservice)
11. [DuplicateService](#11-duplicateservice)
12. [HealthScoreService](#12-healthscoreservice)
13. [DiffService](#13-diffservice)
14. [ExportService](#14-exportservice)
15. [PluginService](#15-pluginservice)
16. [Error handling at the service boundary](#16-error-handling-at-the-service-boundary)
17. [Open questions / future](#17-open-questions--future)

---

## 1. Role of the application layer

The application layer turns user intentions into orchestrated work over the pure domain. It is the "conductor": it knows the steps of each use case (open → parse → validate → fix → export) but delegates *how* each step is technically performed to adapters behind ports.

Responsibilities that belong here (and nowhere else):

- Holding **application state** that is not pure domain — the current `Session`, the undo/redo stacks, in-flight tasks, the active profile.
- **Sequencing** multi-step use cases and coordinating the `TaskManager`.
- **Translating** domain exceptions into result objects/signals the UI can present.
- **Enforcing application policy** — e.g. "show preview + affected count before a bulk fix", "autosave on each committed transaction".

Responsibilities that do **not** belong here: parsing/serialization details (infrastructure), widget layout/event handling (ui), and pure rules/scoring/diff math (domain).

---

## 2. Dependency posture: ports, not adapters

Every service receives its collaborators as **constructor-injected domain ports** (Protocols from `domain/ports.py`). A service never imports `infrastructure/` or `PySide6`. This is what makes services unit-testable with fakes and keeps the dependency rule intact.

```mermaid
graph LR
    subgraph application
        SVC[Any Service]
    end
    subgraph domain
        PORT["Port (Protocol)<br/>Parser / Rule / Exporter / …"]
    end
    subgraph infrastructure
        ADAPT["Adapter<br/>CsvParser / XlsxExporter / …"]
    end
    SVC -->|depends on| PORT
    ADAPT -.->|implements| PORT
    note["main.py injects the adapter<br/>where the port is expected"]
```

The arrow from the service points at the **port** in the domain; the adapter also points inward at the port. The concrete binding happens only in the composition root ([04-dependency-injection.md](04-dependency-injection.md)).

---

## 3. Common service conventions

- **Construction:** all dependencies via `__init__`; no service news up its own infrastructure or reads globals.
- **Logging:** via the injected `Logger` port (structured context), never `print` or module-level loggers tied to infra.
- **Threading:** services run on the Qt main thread; any heavy work is submitted to the `TaskManager`, which runs it on a `QThread` worker. Services therefore expose both synchronous helpers (cheap) and task-submitting methods (heavy). See [05-concurrency-and-threading.md](05-concurrency-and-threading.md).
- **Results:** heavy operations return a `Task`/handle and communicate via signals (`progress`, `issuesBatch`, `finished`, `failed`); cheap operations return domain values directly.
- **Errors:** domain exceptions are caught at the service boundary and converted into `failed(error)` signals or returned result objects carrying a `user_message` (§16).
- **Cancellation:** task-submitting methods accept/return a cancellation token; cooperative cancellation is checked between chunks.

Shared signal/result vocabulary (illustrative, framework-neutral):

```python
from __future__ import annotations
from dataclasses import dataclass
from typing import Generic, TypeVar

T = TypeVar("T")

@dataclass(frozen=True, slots=True)
class ServiceError:
    user_message: str          # plain-language, safe to show in a dialog
    code: str                  # stable error code for tests/telemetry-free routing
    detail: str | None = None  # technical detail -> log only

@dataclass(frozen=True, slots=True)
class Result(Generic[T]):
    """Returned by cheap, synchronous service calls."""
    value: T | None
    error: ServiceError | None
    @property
    def ok(self) -> bool: ...
```

---

## 4. Service collaboration map

```mermaid
graph TD
    UI[ui/ controllers] --> SESS[SessionService]
    UI --> VAL[ValidationService]
    UI --> FIX[FixService]
    UI --> SCH[SchemaService]
    UI --> DUP[DuplicateService]
    UI --> HS[HealthScoreService]
    UI --> DIFF[DiffService]
    UI --> EXP[ExportService]
    UI --> PLG[PluginService]

    SESS --> IMP[ImportService]
    SESS --> SStore[(SessionStore port)]
    IMP --> Parser[(Parser port)]
    IMP --> TM[TaskManager]
    VAL --> RR[(RuleRegistry port)]
    VAL --> TM
    VAL --> HS
    FIX --> Fixer[(Fixer port)]
    FIX --> DIFF
    SCH --> SV[(SchemaValidator port)]
    DUP --> TM
    HS --> Scoring[domain.scoring]
    DIFF --> Diffing[domain.diffing]
    EXP --> Exporter[(Exporter port)]
    EXP --> TM
    PLG --> RR
    PLG --> Plugins[entry-point discovery]

    SESS -. autosave .-> SStore
    FIX -. record edits .-> SESS

    classDef port fill:#eef,stroke:#88a;
```

Round-bracketed nodes are **domain ports** (injected). Plain nodes are sibling services. Heavy operations route through `TaskManager`.

---

## 5. TaskManager

Owns the worker infrastructure that keeps the UI responsive. The threading contract is specified in detail in [05-concurrency-and-threading.md](05-concurrency-and-threading.md); here is the application-facing API.

**Responsibilities:** create/own `QThread` workers; submit cancellable tasks; forward worker signals to the main thread; enforce a bounded worker pool; serialize results back to the main thread.

**Collaborators:** `Worker(QObject)` instances (run on `QThread`); a `CancellationToken`; the injected `Logger`.

```python
from __future__ import annotations
from typing import Protocol, Callable, TypeVar

R = TypeVar("R")

class CancellationToken(Protocol):
    def is_cancelled(self) -> bool: ...
    def cancel(self) -> None: ...

class Task(Protocol[R]):
    """Handle to in-flight work. Exposes Qt signals (described elsewhere):
    progress(int), finished(R), failed(ServiceError). Some tasks also emit
    issuesBatch(list[Issue])."""
    @property
    def token(self) -> CancellationToken: ...
    def cancel(self) -> None: ...

class TaskManager:
    def __init__(self, logger: "Logger", max_workers: int = 2) -> None: ...

    def submit(
        self,
        work: Callable[[CancellationToken], R],
        *,
        on_progress: Callable[[int], None] | None = None,
        on_finished: Callable[[R], None] | None = None,
        on_failed: Callable[["ServiceError"], None] | None = None,
    ) -> Task[R]:
        """Run `work` on a worker thread; wire its signals to the callbacks
        (delivered on the main thread). Returns a cancellable Task handle."""
        ...

    def cancel_all(self) -> None: ...
    def shutdown(self) -> None:
        """Cooperatively cancel and join all workers (called at app exit)."""
        ...
```

**Sequence (generic heavy op):** service builds a `work` callable closing over the `Dataset` and ports → `submit` → worker runs, checking `token.is_cancelled()` between chunks, emitting `progress`/`issuesBatch` → on completion emits `finished`/`failed` → callbacks marshalled to the main thread → service updates session/UI.

---

## 6. SessionService

The front door for the document lifecycle. The UI talks to `SessionService` first for open/save/restore; it delegates parsing to `ImportService` and persistence to the `SessionStore` port.

**Responsibilities:** create/open/save/close sessions; maintain the current `Session`; coordinate import; drive autosave/crash-recovery via the `SessionStore`; expose recent-sessions list.

**Collaborators:** `ImportService`, `SessionStore` (port), `ConfigStore` (port, recent list), `Logger` (port).

```python
class SessionService:
    def __init__(
        self,
        import_service: "ImportService",
        session_store: "SessionStore",
        config: "ConfigStore",
        logger: "Logger",
    ) -> None: ...

    @property
    def current(self) -> "Session | None": ...

    def open_file(self, path: str, options: "ParseOptions") -> "Task[Dataset]":
        """Create a Session for `path`, kick off import (via ImportService),
        bind the resulting Dataset, and start autosave journaling."""
        ...

    def new_session(self, source: "SourceRef", options: "ParseOptions") -> "Session": ...
    def save_session(self, path: str | None = None) -> "Result[None]":
        """Serialize the current Session via SessionStore (atomic temp+rename)."""
        ...
    def load_session(self, path: str) -> "Task[Dataset]":
        """Restore a saved Session: re-open source, replay fix_journal."""
        ...
    def close_session(self) -> "Result[None]": ...

    def list_recent(self) -> "tuple[SourceRef, ...]": ...
    def autosave(self) -> None:
        """Flush Session + fix journal to the autosave file. Called on each
        committed transaction and on a periodic timer (see 08-crash-recovery)."""
        ...
    def offer_recovery(self) -> "Session | None":
        """On startup after abnormal exit, return a recoverable Session if the
        autosave journal exists, for the UI to prompt restore."""
        ...
```

See [09-session-management.md](09-session-management.md) and [08-crash-recovery.md](08-crash-recovery.md).

---

## 7. ImportService

Owns parsing orchestration. It selects the right `Parser` (by detected format) and streams the source into a `Dataset` on a worker thread.

**Responsibilities:** detect format; resolve the `Parser` for it; run a cancellable, progress-reporting streaming parse into a `Dataset`; surface `ParseError`/`UnsupportedFormatError` as actionable failures.

**Collaborators:** `Parser` ports (one per format, resolved via the registry or an injected mapping), a `Dataset` factory (port/adapter), `TaskManager`, `Logger`.

```python
class ImportService:
    def __init__(
        self,
        parsers: "Mapping[str, Parser]",   # format -> Parser adapter (injected)
        dataset_factory: "DatasetFactory",
        task_manager: "TaskManager",
        logger: "Logger",
    ) -> None: ...

    def detect_format(self, path: str) -> str:
        """Sniff format from extension + content (delimiter/charset sniffing for
        CSV). Returns one of csv|tsv|xlsx|xls|json|xml."""
        ...

    def import_file(self, path: str, options: "ParseOptions") -> "Task[Dataset]":
        """Resolve a Parser, stream chunks into a Dataset on a worker, emit
        progress, return the Dataset on finished. Raises UnsupportedFormatError
        if no parser matches."""
        ...

    def sample(self, path: str, n_rows: int, options: "ParseOptions") -> "Result[Dataset]":
        """Cheap, bounded read of the first n_rows (for schema inference /
        preview / dialect confirmation). Not heavy → may run synchronously."""
        ...
```

**Sequence (`import_file`):** `detect_format` → choose `Parser` → `TaskManager.submit(work)` where `work` calls `parser.parse(path, options)` yielding chunks → each chunk appended to the `Dataset` via the factory's store → `progress` emitted per chunk → `finished(Dataset)`. See [../03-engine/09-parsers.md](../03-engine/09-parsers.md), [06-large-file-streaming.md](06-large-file-streaming.md).

---

## 8. ValidationService

Runs the rule engine over a `Dataset` and streams `Issue`s to the UI in batches.

**Responsibilities:** resolve the enabled rules for the active profile from the `RuleRegistry`; ask the engine to **plan** execution (per-chunk vs. full-pass rules); run validation on a worker; stream `issuesBatch`; emit per-rule `RuleResult`s and forward them to `HealthScoreService`.

**Collaborators:** `RuleRegistry` (port), the domain rule **engine** (`domain.rules.engine`), `TaskManager`, `HealthScoreService`, `ConfigStore` (enabled rules/params), `Logger`.

```python
class ValidationService:
    def __init__(
        self,
        registry: "RuleRegistry",
        task_manager: "TaskManager",
        health: "HealthScoreService",
        config: "ConfigStore",
        logger: "Logger",
    ) -> None: ...

    def validate(
        self,
        dataset: "Dataset",
        profile: str | None = None,
        schema: "Schema | None" = None,
    ) -> "Task[tuple[RuleResult, ...]]":
        """Plan + run enabled rules over the dataset on a worker. Emits
        issuesBatch(list[Issue]) incrementally (first issues < 2s target) and
        finished(tuple[RuleResult,...]). Schema rules included when schema given."""
        ...

    def validate_subset(
        self, dataset: "Dataset", rows: "Sequence[int]"
    ) -> "Task[tuple[RuleResult, ...]]":
        """Re-validate only the given rows (after a fix) for incremental update."""
        ...

    def enabled_rules(self, profile: str | None) -> "tuple[str, ...]": ...
```

**Sequence (`validate`):** resolve enabled `Rule`s → `engine.plan(rules)` partitions into per-chunk and full-pass rules → `TaskManager.submit` → worker iterates `dataset.chunks(size)`, runs per-chunk rules, accumulates state for full-pass rules, runs full-pass rules after the stream → emits `issuesBatch` per batch and `RuleResult`s at the end → `HealthScoreService.recompute(results)`. See [../03-engine/01-rule-engine.md](../03-engine/01-rule-engine.md).

---

## 9. FixService

Owns the fix lifecycle and the **undo/redo stacks** (Command pattern). All mutation of the staging layer flows through here so it can be journaled and reversed.

**Responsibilities:** build `FixCommand`s from `Fixer`s for single, bulk, and "Fix All" operations; produce a **preview + affected count** before committing; apply/commit to the staging layer; maintain linear undo/redo stacks (bulk = one transaction); record committed edits into the `Session` (autosave); expose the action history.

**Collaborators:** `Fixer` ports (paired to rules by `rule_id`, via `RuleRegistry`), `DiffService` (preview changeset), `SessionService` (journal committed edits), the active `Dataset`, `Logger`.

```python
class FixService:
    def __init__(
        self,
        registry: "RuleRegistry",
        diff_service: "DiffService",
        session_service: "SessionService",
        logger: "Logger",
    ) -> None: ...

    # ---- building (no mutation yet) ----
    def build_fix(self, dataset: "Dataset", issue: "Issue") -> "FixCommand":
        """Resolve the Fixer for issue.rule_id, produce a single reversible
        FixCommand (not yet applied)."""
        ...
    def build_bulk_fix(
        self, dataset: "Dataset", issues: "Sequence[Issue]"
    ) -> "FixCommand":
        """One FixCommand wrapping edits for all matching issues = one undoable
        transaction."""
        ...

    # ---- preview before commit ----
    def preview(self, command: "FixCommand") -> "Changeset":
        """Return the structured changeset + affected count for confirmation,
        WITHOUT mutating the dataset (delegates to DiffService)."""
        ...

    # ---- commit / staging ----
    def apply(self, dataset: "Dataset", command: "FixCommand") -> "Result[Changeset]":
        """Apply to STAGING, push onto undo stack, clear redo stack, journal the
        edits to the Session, return the changeset. Source file never touched."""
        ...

    # ---- undo / redo ----
    def undo(self, dataset: "Dataset") -> "Result[Changeset]": ...
    def redo(self, dataset: "Dataset") -> "Result[Changeset]": ...
    def can_undo(self) -> bool: ...
    def can_redo(self) -> bool: ...
    def history(self) -> "tuple[str, ...]":
        """Labels of commands on the undo stack for the Action History panel."""
        ...
    def jump_to(self, index: int, dataset: "Dataset") -> "Result[None]":
        """Undo/redo to reach a specific point in linear history (jump-to-state)."""
        ...

    # ---- staging commit/discard at the session level ----
    def commit_staging(self) -> "Result[None]": ...
    def discard_staging(self, dataset: "Dataset") -> "Result[None]":
        """Revert all staged commands (full undo to clean state)."""
        ...
```

**Invariants enforced here:** every applied command is reversible; a bulk op is one transaction; redo is cleared on new apply; the original file is never mutated; bulk ops require affected-count confirmation (the UI calls `preview` first). See [../03-engine/06-fix-engine.md](../03-engine/06-fix-engine.md) and [../03-engine/07-undo-redo.md](../03-engine/07-undo-redo.md).

---

## 10. SchemaService

Manages schemas and runs schema validation against the `SchemaValidator` port.

**Responsibilities:** create/load/save schemas (JSON); infer a draft schema from a sample; validate a dataset against the active schema, producing typed `Issue`s; set the active schema on the `Session`.

**Collaborators:** `SchemaValidator` (port), `ImportService.sample` (for inference input), `SessionService` (active schema), `ConfigStore` (recent schemas), `Logger`.

```python
class SchemaService:
    def __init__(
        self,
        validator: "SchemaValidator",
        session_service: "SessionService",
        logger: "Logger",
    ) -> None: ...

    def load(self, path: str) -> "Result[Schema]": ...
    def save(self, schema: "Schema", path: str) -> "Result[None]": ...
    def infer(self, sample: "Dataset") -> "Schema":
        """Produce a DRAFT schema (types, required, simple constraints) from a
        sample. User reviews/edits before activating."""
        ...
    def set_active(self, schema: "Schema | None") -> None: ...
    def validate_against_schema(
        self, dataset: "Dataset", schema: "Schema"
    ) -> "Task[tuple[Issue, ...]]":
        """Run the SchemaValidator over the dataset; emit issues. Often invoked
        together with ValidationService (schema rules are part of the run)."""
        ...
```

See [../03-engine/04-schema-validation.md](../03-engine/04-schema-validation.md).

---

## 11. DuplicateService

Runs exact + fuzzy duplicate detection and produces `DuplicateGroup`s.

**Responsibilities:** exact detection via composite-key hashing over selected columns; fuzzy detection via normalized blocking + similarity with a configurable threshold; group rows; choose a representative; (documented) merge capability.

**Collaborators:** the duplicate-detection logic (configurable, may live in a domain rule + infra similarity helpers behind a port), `TaskManager`, `Logger`.

```python
class DuplicateService:
    def __init__(
        self, task_manager: "TaskManager", logger: "Logger"
    ) -> None: ...

    def detect_exact(
        self, dataset: "Dataset", key_columns: "Sequence[str]"
    ) -> "Task[tuple[DuplicateGroup, ...]]":
        """Composite-key hashing over key_columns; confidence = 1.0."""
        ...

    def detect_fuzzy(
        self,
        dataset: "Dataset",
        key_columns: "Sequence[str]",
        threshold: float = 0.85,
    ) -> "Task[tuple[DuplicateGroup, ...]]":
        """Normalized blocking + similarity (token/Levenshtein/Jaro-Winkler);
        groups with confidence in [threshold, 1.0)."""
        ...

    def build_merge(
        self, dataset: "Dataset", group: "DuplicateGroup"
    ) -> "FixCommand":
        """Produce a reversible merge/remove command for a group (documented
        capability; routed through FixService for undo)."""
        ...
```

See [../03-engine/03-duplicate-detection.md](../03-engine/03-duplicate-detection.md).

---

## 12. HealthScoreService

Computes and caches the dataset `HealthScore` from `RuleResult`s using the pure scoring logic.

**Responsibilities:** aggregate per-rule outcomes (1.0/0.5/0.0) weighted by affected-row ratio and configurable dimension weights into a single 0–100 score + per-dimension breakdown; expose drill-down (dimension → contributing rules → issues); recompute on new validation results.

**Collaborators:** `domain.scoring` (pure math), `ConfigStore` (dimension weights), `Logger`.

```python
class HealthScoreService:
    def __init__(self, config: "ConfigStore", logger: "Logger") -> None: ...

    def recompute(self, results: "Sequence[RuleResult]") -> "HealthScore":
        """Aggregate via domain.scoring using configured dimension weights;
        cache and return."""
        ...
    @property
    def current(self) -> "HealthScore | None": ...
    def drill_down(self, dimension: "Dimension") -> "tuple[str, ...]":
        """Rule ids contributing to a dimension (UI links these to issues)."""
        ...
    def weights(self) -> "Mapping[Dimension, float]": ...
    def set_weights(self, weights: "Mapping[Dimension, float]") -> None: ...
```

See [../03-engine/05-health-score.md](../03-engine/05-health-score.md).

---

## 13. DiffService

Computes the structured `Changeset` powering preview and the side-by-side diff viewer (structured, not text-based).

**Responsibilities:** compute a structured changeset for a single command (preview), for the whole staging set (full before/after), and for arbitrary before/after states; supply affected counts and per-`FixType` grouping for color-coding; back the diff viewer's synced before/after grids.

**Collaborators:** `domain.diffing` (pure), the active `Dataset`, `Logger`.

```python
class DiffService:
    def __init__(self, logger: "Logger") -> None: ...

    def changeset_for_command(
        self, dataset: "Dataset", command: "FixCommand"
    ) -> "Changeset":
        """Compute the structured changeset a command WOULD produce, without
        applying it (used by FixService.preview)."""
        ...
    def session_changeset(self, dataset: "Dataset") -> "Changeset":
        """Aggregate all staged edits (original vs current) for the diff viewer."""
        ...
    def cell_diff(self, dataset: "Dataset", ref: "CellRef") -> "CellEdit | None":
        """Value-level diff for a single cell (original vs staged)."""
        ...
```

See [../03-engine/08-diff-engine.md](../03-engine/08-diff-engine.md) and [../05-ui-ux/06-diff-viewer-ui.md](../05-ui-ux/06-diff-viewer-ui.md).

---

## 14. ExportService

Streams the cleaned dataset to an output format and optionally a change-log.

**Responsibilities:** resolve the `Exporter` for the target format; stream the (staged/committed) dataset to disk on a worker with progress; honor export options (delimiter, encoding default UTF-8, sheet name, JSON shape, XML mapping); optionally emit a change-log summarizing applied fixes; manage saveable export profiles. Atomic write (temp + rename).

**Collaborators:** `Exporter` ports (per format), `DiffService` (change-log summary), `ConfigStore` (export profiles/last settings), `TaskManager`, `Logger`.

```python
class ExportService:
    def __init__(
        self,
        exporters: "Mapping[str, Exporter]",   # format -> Exporter adapter
        diff_service: "DiffService",
        config: "ConfigStore",
        task_manager: "TaskManager",
        logger: "Logger",
    ) -> None: ...

    def export(
        self,
        dataset: "Dataset",
        path: str,
        fmt: str,
        options: "ExportOptions",
    ) -> "Task[None]":
        """Resolve an Exporter, stream the dataset to `path` on a worker (atomic
        temp+rename), emit progress."""
        ...
    def export_change_log(
        self, dataset: "Dataset", path: str, fmt: str = "csv"
    ) -> "Task[None]":
        """Write a summary of all applied fixes (from DiffService.session_changeset)."""
        ...
    def save_profile(self, name: str, options: "ExportOptions") -> "Result[None]": ...
    def load_profile(self, name: str) -> "Result[ExportOptions]": ...
```

See [../03-engine/10-export-engine.md](../03-engine/10-export-engine.md).

---

## 15. PluginService

Discovers, validates, loads, and registers plugins, extending the registry at runtime while isolating failures.

**Responsibilities:** discover plugins via `importlib.metadata.entry_points` for groups `importdoctor.rules`, `importdoctor.fixers`, `importdoctor.parsers`, `importdoctor.exporters`, `importdoctor.schemas`; validate the `plugin.toml` manifest; check `api_version` compatibility; load → init → register into the `RuleRegistry`; isolate failures (one bad plugin cannot crash the app); enforce the offline/permissions model; support enable/disable and shutdown.

**Collaborators:** `RuleRegistry` (port), `ConfigStore` (enabled plugins), `Logger`. Discovery/loading details in [../04-plugins/01-plugin-architecture.md](../04-plugins/01-plugin-architecture.md) and [../04-plugins/03-plugin-lifecycle-and-security.md](../04-plugins/03-plugin-lifecycle-and-security.md).

```python
class PluginService:
    def __init__(
        self,
        registry: "RuleRegistry",
        config: "ConfigStore",
        logger: "Logger",
        api_version: str,
    ) -> None: ...

    def discover(self) -> "tuple[PluginInfo, ...]":
        """Enumerate entry points across the importdoctor.* groups; read manifests."""
        ...
    def load_enabled(self) -> "tuple[PluginInfo, ...]":
        """Validate manifest → check api_version → load → init → register, per
        plugin, each wrapped in try/except. A failing plugin is logged as a
        PluginError, disabled, and skipped; others continue."""
        ...
    def enable(self, plugin_id: str) -> "Result[None]": ...
    def disable(self, plugin_id: str) -> "Result[None]": ...
    def shutdown(self) -> None:
        """Call each loaded plugin's shutdown hook (best-effort, isolated)."""
        ...
```

**Lifecycle:** discover → validate manifest → check api_version compat → load → init → register → (run) → shutdown. Built-in rules/fixers/parsers/exporters self-register via a `@register` decorator at import time; plugins extend the same `RuleRegistry` at runtime.

---

## 16. Error handling at the service boundary

The service layer is the boundary where typed domain exceptions become user-presentable outcomes. The contract: services **catch** domain exceptions, **log** full detail via the `Logger` port, and **surface** a plain-language `ServiceError`/`failed(error)` — never a raw stack trace.

```python
# illustrative boundary pattern (inside a service method / worker callback)
try:
    dataset = parser.parse(path, options)
except UnsupportedFormatError as e:
    self.logger.warning("import.unsupported", path=path, detail=e.detail)
    return Result(value=None, error=ServiceError(
        user_message=e.user_message, code="import.unsupported_format"))
except ParseError as e:
    self.logger.error("import.parse_failed", path=path, detail=e.detail)
    return Result(value=None, error=ServiceError(
        user_message=e.user_message, code="import.parse_error", detail=e.detail))
```

For task-submitting methods the same mapping happens inside the worker and is delivered via the `failed(ServiceError)` signal on the main thread. The UI renders `user_message` in an actionable dialog. See [07-error-handling-and-logging.md](07-error-handling-and-logging.md).

---

## 17. Open questions / future

- **Service registry vs. direct injection:** services are injected directly today; a lightweight service locator could reduce composition-root verbosity but risks hiding dependencies — deferred.
- **Cross-service eventing:** `FixService → SessionService` (journal) and `ValidationService → HealthScoreService` are direct calls. A small in-app event bus could decouple these if the graph grows.
- **Multi-document coordination:** a `WorkspaceService` above `SessionService` would be needed for tabs/multiple open files.
- **Incremental re-validation scope:** `validate_subset` covers row-local rules; cross-row rules (duplicates) may need full re-runs — heuristics TBD in [../03-engine/01-rule-engine.md](../03-engine/01-rule-engine.md).
