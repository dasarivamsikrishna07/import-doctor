# Dependency Injection & Composition Root

**Document:** 02-architecture/04-dependency-injection.md
**Status:** Draft v1.0
**Last updated:** 2026-06-28
**Related:** [01-architecture-overview.md](01-architecture-overview.md), [02-domain-model.md](02-domain-model.md), [03-application-services.md](03-application-services.md), [05-concurrency-and-threading.md](05-concurrency-and-threading.md), [10-configuration.md](10-configuration.md), [../04-plugins/01-plugin-architecture.md](../04-plugins/01-plugin-architecture.md), [../06-development/03-data-models-and-interfaces.md](../06-development/03-data-models-and-interfaces.md), [../07-quality/01-testing-strategy.md](../07-quality/01-testing-strategy.md)

## Purpose

This document specifies how Import Doctor assembles its object graph: **manual constructor injection with no DI framework**, centralized in a single composition root (`main.py`). It defines the container/factory pattern, object lifetimes/scopes, how domain ports are bound to infrastructure adapters, how plugins extend the graph at runtime, and the testing seams that let fakes be injected. Illustrative wiring pseudocode is included.

## Table of Contents

1. [Principles](#1-principles)
2. [Why no DI framework](#2-why-no-di-framework)
3. [The composition root (main.py)](#3-the-composition-root-mainpy)
4. [The container / factory pattern](#4-the-container--factory-pattern)
5. [Binding ports to adapters](#5-binding-ports-to-adapters)
6. [Object lifetimes & scopes](#6-object-lifetimes--scopes)
7. [Startup sequence](#7-startup-sequence)
8. [Wiring pseudocode](#8-wiring-pseudocode)
9. [Plugins: extending the graph at runtime](#9-plugins-extending-the-graph-at-runtime)
10. [Testing seams: injecting fakes](#10-testing-seams-injecting-fakes)
11. [Anti-patterns to avoid](#11-anti-patterns-to-avoid)
12. [Open questions / future](#12-open-questions--future)

---

## 1. Principles

1. **Constructor injection only.** Every collaborator a class needs is passed to its `__init__`. No service reaches out to a global, a singleton, or a service locator to find a dependency.
2. **Depend on ports, get adapters.** Services and the UI are typed against domain **ports** (Protocols). The composition root supplies the concrete **adapters**.
3. **One place knows the concretes.** Only `main.py` imports concrete infrastructure types. Everything else imports ports/types from `domain` and service classes from `application`.
4. **Explicit over magic.** Wiring is plain Python you can read top to bottom. No decorators-as-DI, no reflection-based auto-wiring, no XML/annotations container.
5. **Lifetimes are deliberate.** Each object's scope (app-singleton, per-session, per-task) is a conscious decision, documented in §6.

---

## 2. Why no DI framework

| Concern | Manual constructor injection | DI framework |
|---------|------------------------------|--------------|
| Readability | Graph is explicit, greppable Python | Hidden behind annotations/containers |
| Startup cost | Minimal; no reflection scan | Extra import + scan time (matters for desktop startup) |
| Packaging | Nothing to bundle/hook in PyInstaller | Another dependency to freeze/debug |
| Determinism | Wiring order is explicit | Resolution order can be implicit |
| Debuggability | Step through `main.py` | Step through framework internals |
| Cost | Some boilerplate in one file | Less boilerplate, more magic |

For a single-process desktop app with a modest, well-understood object graph, the boilerplate of explicit wiring is a feature, not a cost. This is consistent with the locked decision in the brief and [ADR-002](../09-adr/ADR-002-hexagonal-architecture.md).

---

## 3. The composition root (main.py)

`main.py` is the **only** module permitted to import concrete types from all four layers. It is the single "dirty" module by design — the place where abstraction meets reality. It contains **no business logic**; it only:

1. Bootstraps configuration and logging.
2. Builds the `RuleRegistry` and triggers built-in self-registration + plugin discovery.
3. Constructs infrastructure adapters (parsers, exporters, dataset factory, stores, logger).
4. Constructs application services, injecting the ports each needs.
5. Constructs the `TaskManager` and the UI (`MainWindow`), injecting services.
6. Starts the Qt event loop and arranges orderly shutdown.

Because all bindings live here, swapping any adapter — a fake in tests, a future SQLite `SessionStore`, a new parser — touches only this file (plus the new adapter module). No service or UI code changes.

```mermaid
graph TD
    MAIN[main.py composition root]
    MAIN --> CFG[QSettingsConfigStore]
    MAIN --> LOG[RotatingFileLogger]
    MAIN --> REG[InMemoryRuleRegistry]
    MAIN --> PARSERS[CSV/XLSX/XLS/JSON/XML parsers]
    MAIN --> EXP[CSV/XLSX/JSON/XML exporters]
    MAIN --> DSF[ArrowDatasetFactory]
    MAIN --> STORE[FileSessionStore]
    MAIN --> SV[DefaultSchemaValidator]
    MAIN --> TM[TaskManager]
    MAIN --> SVCS[application services]
    MAIN --> MW[MainWindow + controllers]
    SVCS -. injected ports .- CFG & LOG & REG & PARSERS & EXP & DSF & STORE & SV
    MW -. injected services .- SVCS
```

---

## 4. The container / factory pattern

Rather than a framework container, Import Doctor uses a small, explicit **`AppContainer`** — a plain class whose attributes are the constructed singletons, built once in a `build()` factory. It is a *composition helper*, not a service locator: services never receive the container; they receive their specific dependencies. The container exists only so `main.py` stays organized and so tests can build a partial graph.

```python
# importdoctor/main.py  (illustrative — signatures/wiring, not full impl)
from __future__ import annotations
from dataclasses import dataclass

# domain (ports + types) — pure
from importdoctor.domain.ports import (
    Parser, Exporter, ConfigStore, SessionStore, Logger,
    RuleRegistry, SchemaValidator,
)
# application (services)
from importdoctor.application.session_service import SessionService
from importdoctor.application.import_service import ImportService
from importdoctor.application.validation_service import ValidationService
from importdoctor.application.fix_service import FixService
from importdoctor.application.schema_service import SchemaService
from importdoctor.application.duplicate_service import DuplicateService
from importdoctor.application.health_score_service import HealthScoreService
from importdoctor.application.diff_service import DiffService
from importdoctor.application.export_service import ExportService
from importdoctor.application.plugin_service import PluginService
from importdoctor.application.task_manager import TaskManager
# infrastructure (concrete adapters) — ONLY imported here
from importdoctor.infrastructure.config.qsettings_config_store import QSettingsConfigStore
from importdoctor.infrastructure.logging.rotating_file_logger import RotatingFileLogger
from importdoctor.infrastructure.registry.in_memory_rule_registry import InMemoryRuleRegistry
from importdoctor.infrastructure.dataset.arrow_dataset import ArrowDatasetFactory
from importdoctor.infrastructure.session.file_session_store import FileSessionStore
from importdoctor.infrastructure.parsers import build_parsers           # format -> Parser
from importdoctor.infrastructure.exporters import build_exporters       # format -> Exporter
from importdoctor.infrastructure.schema.default_validator import DefaultSchemaValidator


@dataclass
class AppContainer:
    """Holds the constructed singleton graph. NOT passed to services — only used
    by the composition root and by tests that want to build a partial graph."""
    config: ConfigStore
    logger: Logger
    registry: RuleRegistry
    parsers: dict[str, Parser]
    exporters: dict[str, Exporter]
    dataset_factory: ArrowDatasetFactory
    session_store: SessionStore
    schema_validator: SchemaValidator
    task_manager: TaskManager
    # application services
    health: HealthScoreService
    diff: DiffService
    import_svc: ImportService
    session: SessionService
    validation: ValidationService
    fix: FixService
    schema: SchemaService
    duplicate: DuplicateService
    export: ExportService
    plugins: PluginService
```

---

## 5. Binding ports to adapters

The binding table the composition root realizes. The left column is the domain Protocol a consumer is typed against; the right column is the concrete class `main.py` instantiates and injects. The full interface catalog is in [../06-development/03-data-models-and-interfaces.md](../06-development/03-data-models-and-interfaces.md).

| Port (domain Protocol) | Bound adapter (infrastructure) | Notes |
|------------------------|--------------------------------|-------|
| `ConfigStore` | `QSettingsConfigStore` | typed accessors over `QSettings` |
| `Logger` | `RotatingFileLogger` | rotating file under user-data/log dir |
| `RuleRegistry` | `InMemoryRuleRegistry` | populated by `@register` + plugins |
| `Parser` (per format) | `CsvParser`, `XlsxParser`, `XlsParser`, `JsonParser`, `XmlParser` | injected as `dict[str, Parser]` |
| `Exporter` (per format) | `CsvExporter`, `XlsxExporter`, `JsonExporter`, `XmlExporter` | injected as `dict[str, Exporter]` |
| `DatasetFactory` | `ArrowDatasetFactory` | builds Arrow-backed `Dataset`s |
| `SessionStore` | `FileSessionStore` | JSON + write-ahead autosave journal |
| `SchemaValidator` | `DefaultSchemaValidator` | validates `Dataset` against `Schema` |

Plugin-provided rules/fixers/parsers/exporters/schemas are bound dynamically into the same `RuleRegistry` at runtime (§9).

---

## 6. Object lifetimes & scopes

There is no scope container; lifetimes are managed by *where an object is held*.

| Scope | Held by | Lifetime | Examples |
|-------|---------|----------|----------|
| **App singleton** | `AppContainer` / `main.py` | Whole process | `ConfigStore`, `Logger`, `RuleRegistry`, parsers, exporters, `SchemaValidator`, `TaskManager`, all services, `MainWindow` |
| **Per-session** | `SessionService.current` | One open document | `Session`, the active `Dataset`, the active `Schema`, `FixService` undo/redo stacks (reset per session) |
| **Per-task** | `TaskManager` | One operation | `Worker(QObject)`, its `QThread`, `CancellationToken` |
| **Transient / per-call** | local scope | One method call | `FixCommand`, `Changeset`, batches of `Issue` |

Notes:

- Services are **app singletons** but hold **per-session state** internally (e.g., `FixService` clears its stacks on session change). This keeps the graph simple while respecting document lifecycle. An alternative — rebuilding session-scoped services per document — is deferred (§12).
- `Worker`/`QThread` objects are strictly per-task and joined/cleaned up by the `TaskManager` (see [05-concurrency-and-threading.md](05-concurrency-and-threading.md)).
- Shutdown is explicit and ordered: `TaskManager.shutdown()` (cancel+join workers) → `PluginService.shutdown()` → flush autosave → close logger.

---

## 7. Startup sequence

```mermaid
sequenceDiagram
    autonumber
    participant OS as OS process start
    participant M as main.py
    participant CFG as QSettingsConfigStore
    participant LOG as RotatingFileLogger
    participant REG as InMemoryRuleRegistry
    participant PLG as PluginService
    participant INFRA as Adapters (parsers/exporters/stores)
    participant SVC as Services
    participant UI as MainWindow
    participant QT as Qt event loop

    OS->>M: launch
    M->>CFG: construct (read user-data dir, prefs)
    M->>LOG: construct (rotating file handler)
    M->>REG: construct
    M->>REG: import builtin packages → @register self-registers rules/fixers/parsers/exporters
    M->>PLG: construct(registry, config, logger, api_version)
    M->>PLG: discover() + load_enabled() (isolated; failures logged, skipped)
    M->>INFRA: construct parsers, exporters, dataset_factory, session_store, schema_validator
    M->>SVC: construct services, injecting ports (constructor injection)
    M->>UI: construct MainWindow(controllers) injecting services
    M->>UI: SessionService.offer_recovery() → prompt restore if autosave present
    M->>QT: app.exec()
    QT-->>M: returns on quit
    M->>SVC: TaskManager.shutdown(); PluginService.shutdown(); autosave flush; logger close
```

Order matters: config + logger first (everything needs them), then the registry populated before services that resolve rules, then adapters, then services, then UI, then the event loop.

---

## 8. Wiring pseudocode

The body of `main.py`'s `build()` and `main()` — illustrative, not the full implementation:

```python
def build(app_dirs: "AppDirs", api_version: str) -> AppContainer:
    # 1) cross-cutting singletons first
    config = QSettingsConfigStore(org="ImportDoctor", app="ImportDoctor")
    logger = RotatingFileLogger(log_dir=app_dirs.log_dir,
                                level=config.get_str("logging.level", "INFO"))

    # 2) registry + built-in self-registration (import side effects)
    registry = InMemoryRuleRegistry()
    import importdoctor.domain.rules.builtin            # @register populates registry
    import importdoctor.infrastructure.parsers          # parser @register
    import importdoctor.infrastructure.exporters        # exporter @register

    # 3) plugins extend the registry at runtime (isolated failures)
    plugins = PluginService(registry, config, logger, api_version=api_version)
    plugins.load_enabled()

    # 4) infrastructure adapters
    parsers   = build_parsers(logger)                   # dict[str, Parser]
    exporters = build_exporters(logger)                 # dict[str, Exporter]
    dataset_factory = ArrowDatasetFactory(spill_dir=app_dirs.cache_dir, logger=logger)
    session_store   = FileSessionStore(data_dir=app_dirs.data_dir, logger=logger)
    schema_validator = DefaultSchemaValidator()

    # 5) leaf services (no service deps) first
    task_manager = TaskManager(logger, max_workers=config.get_int("tasks.workers", 2))
    health = HealthScoreService(config, logger)
    diff   = DiffService(logger)

    # 6) services that depend on other services / ports
    import_svc = ImportService(parsers, dataset_factory, task_manager, logger)
    session    = SessionService(import_svc, session_store, config, logger)
    validation = ValidationService(registry, task_manager, health, config, logger)
    fix        = FixService(registry, diff, session, logger)
    schema     = SchemaService(schema_validator, session, logger)
    duplicate  = DuplicateService(task_manager, logger)
    export     = ExportService(exporters, diff, config, task_manager, logger)

    return AppContainer(
        config=config, logger=logger, registry=registry, parsers=parsers,
        exporters=exporters, dataset_factory=dataset_factory,
        session_store=session_store, schema_validator=schema_validator,
        task_manager=task_manager, health=health, diff=diff, import_svc=import_svc,
        session=session, validation=validation, fix=fix, schema=schema,
        duplicate=duplicate, export=export, plugins=plugins,
    )


def main(argv: list[str]) -> int:
    from PySide6.QtWidgets import QApplication
    app = QApplication(argv)
    app_dirs = resolve_app_dirs()                       # OS-appropriate user dirs
    container = build(app_dirs, api_version="1.0")
    apply_theme(app, container.config)                  # QSS + tokens

    from importdoctor.ui.main_window import MainWindow
    window = MainWindow(
        session=container.session, validation=container.validation,
        fix=container.fix, schema=container.schema, duplicate=container.duplicate,
        health=container.health, diff=container.diff, export=container.export,
        plugins=container.plugins, config=container.config, logger=container.logger,
    )

    recoverable = container.session.offer_recovery()
    if recoverable is not None:
        window.prompt_restore(recoverable)

    window.show()
    try:
        return app.exec()
    finally:
        container.task_manager.shutdown()
        container.plugins.shutdown()
        container.session.autosave()
        container.logger.close()
```

Note how `MainWindow` is handed **services** (application layer), never adapters; and services were handed **ports**, never each other's adapters.

---

## 9. Plugins: extending the graph at runtime

Plugins are the one place the object graph grows after startup, but they do so **only through the registry** — they never get a reference to the container or to services. The flow:

```mermaid
graph LR
    EP["entry_points<br/>importdoctor.rules / .fixers /<br/>.parsers / .exporters / .schemas"]
    PLG[PluginService]
    MAN[plugin.toml manifest]
    REG[RuleRegistry]
    SVC["services resolve via port<br/>(unchanged)"]

    EP --> PLG
    MAN --> PLG
    PLG -->|validate → check api_version → load → init → register| REG
    REG --> SVC
```

- **Discovery:** `importlib.metadata.entry_points` over the five `importdoctor.*` groups.
- **Validation/compat:** the `plugin.toml` manifest (id, name, version, api_version, entry points, permissions) is validated and `api_version` compatibility checked before loading.
- **Registration:** the plugin's objects register into the same `RuleRegistry` the built-ins use, so services resolve plugin and built-in capabilities uniformly — no service code changes.
- **Isolation:** each plugin load is wrapped in try/except; a failure is logged as `PluginError`, the plugin is disabled, and the rest of the graph is unaffected.
- **Offline/permissions:** the core blocks network by default; a plugin must declare permissions in its manifest. See [../04-plugins/01-plugin-architecture.md](../04-plugins/01-plugin-architecture.md) and [../04-plugins/03-plugin-lifecycle-and-security.md](../04-plugins/03-plugin-lifecycle-and-security.md).

Because plugins extend a *port-backed registry*, they extend the system's capabilities without ever touching the composition root's static wiring.

---

## 10. Testing seams: injecting fakes

Constructor injection makes every collaborator a seam. Tests construct a service with **fake ports** — no Qt, no files, no real parsers — and assert behavior. This is the backbone of the service-level testing strategy ([../07-quality/01-testing-strategy.md](../07-quality/01-testing-strategy.md)).

```python
# tests/application/test_validation_service.py  (illustrative)
class FakeRegistry:                      # implements RuleRegistry Protocol
    def __init__(self, rules): self._rules = rules
    def rules_for(self, profile=None): return self._rules
    # ... other Protocol methods as no-ops/fakes

class InlineTaskManager:                 # runs work synchronously, no QThread
    def submit(self, work, *, on_progress=None, on_finished=None, on_failed=None):
        try:
            result = work(NeverCancelled())
            if on_finished: on_finished(result)
        except Exception as e:
            if on_failed: on_failed(to_service_error(e))
        return DummyTask(result)

class CapturingLogger:                    # implements Logger Protocol; records calls
    def __init__(self): self.records = []
    def info(self, event, **ctx): self.records.append((event, ctx))
    # ...

def test_validate_streams_issues_and_results():
    svc = ValidationService(
        registry=FakeRegistry([EmailFormatRule()]),
        task_manager=InlineTaskManager(),
        health=FakeHealthScoreService(),
        config=FakeConfigStore({"validation.profile": "default"}),
        logger=CapturingLogger(),
    )
    ds = InMemoryDataset(rows=[...])      # a pure test Dataset implementing the Protocol
    task = svc.validate(ds)
    assert collected_issues and collected_results   # via captured callbacks
```

Key seams:

- **`TaskManager`** → an inline/synchronous fake removes thread nondeterminism from tests.
- **Every port** (`Parser`, `Rule`, `Fixer`, `Exporter`, `SchemaValidator`, `RuleRegistry`, `ConfigStore`, `SessionStore`, `Logger`) → a fake/stub satisfying the Protocol.
- **`Dataset`** → a tiny in-memory implementation of the `Dataset` Protocol for deterministic fixtures.
- **`partial container build`** → tests may call a trimmed `build()` to assemble just the slice under test.

Because the domain is pure and services depend on ports, the majority of the test suite needs neither Qt nor the filesystem.

---

## 11. Anti-patterns to avoid

| Anti-pattern | Why it's banned | Correct approach |
|--------------|-----------------|------------------|
| Service-locator (passing the container around) | Hides real dependencies; breaks testability | Inject specific ports/services via `__init__` |
| Module-level singletons / globals for adapters | Untestable, hidden lifetime, import-order bugs | Construct in `main.py`, inject |
| Importing `infrastructure` from a service | Violates the dependency rule (fails import-lint) | Depend on the domain port |
| Importing `PySide6` in a service or domain | Couples core to UI toolkit | Keep Qt in `ui/`; communicate via signals/callbacks |
| Lazy `import` inside a service to dodge the rule | Defeats the architecture; still a violation | Re-think the dependency; inject a port |
| Newing up a parser inside `ImportService` | Hardcodes a concrete adapter | Inject the `parsers` mapping |

All of the above are caught either by import-lint ([01-architecture-overview.md §12](01-architecture-overview.md#12-boundary-enforcement-import-lint)) or by code review.

---

## 12. Open questions / future

- **Session-scoped sub-container:** rebuilding session-scoped services (or a `SessionContext`) per open document would make per-document lifetime explicit and enable multi-document/tabs cleanly. Deferred until the multi-document feature is scheduled.
- **Config-driven adapter selection:** a future SQLite `SessionStore` or alternative dataset backend could be selected by a config key, with `build()` choosing the binding — still all in the composition root.
- **Lazy adapter construction:** rarely-used adapters (e.g., a specific exporter) could be constructed on first use via small factories to trim startup time, if startup benchmarks demand it.
- **Plugin dependency injection:** whether/how plugins may request a narrow, sanctioned set of host services (read-only) without breaching isolation is an open design question for the SDK ([../04-plugins/02-plugin-sdk.md](../04-plugins/02-plugin-sdk.md)).
