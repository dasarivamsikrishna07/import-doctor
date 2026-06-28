# Architecture Overview

**Document:** 02-architecture/01-architecture-overview.md
**Status:** Draft v1.0
**Last updated:** 2026-06-28
**Related:** [02-domain-model.md](02-domain-model.md), [03-application-services.md](03-application-services.md), [04-dependency-injection.md](04-dependency-injection.md), [05-concurrency-and-threading.md](05-concurrency-and-threading.md), [../06-development/01-folder-structure.md](../06-development/01-folder-structure.md), [../06-development/03-data-models-and-interfaces.md](../06-development/03-data-models-and-interfaces.md), [../09-adr/ADR-002-hexagonal-architecture.md](../09-adr/ADR-002-hexagonal-architecture.md)

## Purpose

This document is the architectural keystone of Import Doctor. It explains the hexagonal (Ports & Adapters) architecture in depth, the four layers and the strict inward dependency rule, how a request flows through the system, the module/package map, the composition root, and how layer boundaries are mechanically enforced in CI. Every other architecture document elaborates on a concern introduced here.

## Table of Contents

1. [Architectural drivers and goals](#1-architectural-drivers-and-goals)
2. [The hexagonal model](#2-the-hexagonal-model)
3. [C4: System context](#3-c4-system-context)
4. [C4: Container view](#4-c4-container-view)
5. [C4: Component view](#5-c4-component-view)
6. [The four layers](#6-the-four-layers)
7. [The dependency rule](#7-the-dependency-rule)
8. [Ports and adapters catalog](#8-ports-and-adapters-catalog)
9. [Request flow: open file → validate](#9-request-flow-open-file--validate)
10. [Module / package map](#10-module--package-map)
11. [The composition root](#11-the-composition-root)
12. [Boundary enforcement (import-lint)](#12-boundary-enforcement-import-lint)
13. [Cross-cutting concerns map](#13-cross-cutting-concerns-map)
14. [Failure modes and edge cases](#14-failure-modes-and-edge-cases)
15. [Open questions / future](#15-open-questions--future)

---

## 1. Architectural drivers and goals

Import Doctor is an **offline-first, cross-platform desktop data-quality platform**. The architecture exists to satisfy a specific, ranked set of drivers:

| # | Driver | Architectural consequence |
|---|--------|---------------------------|
| 1 | **Offline + privacy guarantee** — no data leaves the machine | Network is blocked by default in the core; only the optional auto-update check may touch the network. See [11-security-and-privacy.md](11-security-and-privacy.md). |
| 2 | **Determinism** — same input ⇒ same issues/fixes | No AI in the core path (ADR-001). The domain is pure Python with no nondeterministic dependencies. |
| 3 | **Large-file performance** — 1M rows / ~500MB without UI freeze | Streaming/chunked I/O, Arrow-backed columnar `Dataset`, worker threads, virtualization. See [06-large-file-streaming.md](06-large-file-streaming.md). |
| 4 | **Extensibility** — third-party rules/fixers/parsers/exporters | Ports & Adapters + a plugin SDK with `importlib.metadata` entry points. See [../04-plugins/01-plugin-architecture.md](../04-plugins/01-plugin-architecture.md). |
| 5 | **Testability** — high coverage on domain/services | Pure domain + dependency injection lets services be tested against fake ports. |
| 6 | **Long-term maintainability** — commercial product, multi-year | Strict layering, a single composition root, mechanically enforced boundaries. |

The over-arching strategy is **Hexagonal Architecture (Ports & Adapters)**, chosen and justified in [ADR-002](../09-adr/ADR-002-hexagonal-architecture.md).

---

## 2. The hexagonal model

The system is a set of concentric rings. The **domain** sits at the center and knows nothing about the outside world. The **application** layer orchestrates use cases against domain abstractions (ports). The outer ring contains the **adapters**: the PySide6 UI on one side (driving adapters) and infrastructure implementations on the other (driven adapters). Dependencies always point **inward**.

```
                       ┌─────────────────────────────────────────────┐
                       │                   ui/  (PySide6)             │   DRIVING side
                       │   MainWindow, Models, Views, Controllers     │   (primary adapters)
                       │                     │                        │
                       │                     ▼  calls services        │
                       │   ┌─────────────────────────────────────┐    │
                       │   │          application/ (services)     │    │
                       │   │  SessionService, ValidationService… │    │
                       │   │                 │                   │    │
                       │   │                 ▼ depends on ports  │    │
                       │   │   ┌─────────────────────────────┐   │    │
                       │   │   │        domain/ (pure)       │   │    │
                       │   │   │ entities, value objects,    │   │    │
                       │   │   │ ports (Protocols), rules,   │   │    │
                       │   │   │ exceptions — NO Qt/pandas/IO│   │    │
                       │   │   └─────────────────────────────┘   │    │
                       │   └─────────────────────────────────────┘    │
                       │                     ▲  implements ports       │
                       │   ┌─────────────────────────────────────┐    │
                       │   │      infrastructure/ (adapters)     │    │   DRIVEN side
                       │   │  parsers, exporters, stores, log…   │    │   (secondary adapters)
                       │   └─────────────────────────────────────┘    │
                       └─────────────────────────────────────────────┘
                                 main.py — composition root wires it all
```

The defining property: **`domain/` defines interfaces (ports); `infrastructure/` provides implementations (adapters); `application/` consumes ports without ever importing an adapter; `ui/` calls `application/`. Concrete wiring happens only in `main.py`.**

---

## 3. C4: System context

At the highest zoom level, Import Doctor is a single self-contained desktop application used by one person on one machine.

```mermaid
graph TD
    User["Knowledge worker<br/>(accountant, HR/payroll,<br/>data analyst, ERP consultant)"]
    App["Import Doctor<br/>(offline desktop app)"]
    FS[("Local filesystem<br/>CSV / XLSX / XLS / JSON / XML")]
    Settings[("OS settings store<br/>QSettings / registry / plist")]
    UserData[("User-data dir<br/>logs, autosave, sessions,<br/>schemas, license, plugins")]
    CDN["Update CDN<br/>(signed JSON manifest)"]:::optional

    User -->|opens, validates, fixes, exports| App
    App -->|reads source / writes clean output| FS
    App -->|reads/writes preferences| Settings
    App -->|journals, logs, autosaves| UserData
    App -.->|OPTIONAL, user-controllable<br/>update check only| CDN

    classDef optional stroke-dasharray: 5 5;
```

Key boundaries:

- **No backend server.** There is no application server, database server, or cloud component. Everything runs in-process.
- **The only network edge** is the optional, disablable auto-update check ([../08-delivery/02-auto-update.md](../08-delivery/02-auto-update.md)). The core engine itself blocks network access (see [11-security-and-privacy.md](11-security-and-privacy.md)).
- **User data never leaves the machine.** This is a contractual product guarantee, not merely a default.

---

## 4. C4: Container view

"Containers" here are not deployment containers (the product ships as a single PyInstaller bundle); they are the major runtime modules within the one process.

```mermaid
graph TD
    subgraph Process["Import Doctor process (single PyInstaller bundle)"]
        direction TB
        MAIN["main.py<br/>composition root + Qt event loop"]
        UI["ui/<br/>PySide6 widgets, Qt models,<br/>controllers — MAIN THREAD only"]
        APP["application/<br/>use-case services + TaskManager"]
        DOM["domain/<br/>entities, value objects,<br/>ports, rule contracts, exceptions"]
        INFRA["infrastructure/<br/>parsers, exporters, config,<br/>session store, logging"]
        WORKERS["QThread worker pool<br/>(Worker(QObject) instances)"]
        PLUGINS["plugins (in-proc)<br/>discovered via entry points"]
    end

    MAIN --> UI
    MAIN --> APP
    MAIN --> INFRA
    UI --> APP
    APP --> DOM
    INFRA -.implements ports.-> DOM
    APP --> WORKERS
    WORKERS --> APP
    PLUGINS -.register into.-> DOM
    MAIN --> PLUGINS
```

Notes:

- **`main.py`** is the only container that references concrete types from every other container. It constructs them and injects dependencies (see §11).
- **`ui/` and the workers** are the two threading domains: UI on the Qt main thread, all heavy work on `QThread` workers owned by the `TaskManager`. See [05-concurrency-and-threading.md](05-concurrency-and-threading.md).
- **Plugins** load in-process but register only through domain ports; a faulty plugin is isolated and cannot crash the app ([../04-plugins/03-plugin-lifecycle-and-security.md](../04-plugins/03-plugin-lifecycle-and-security.md)).

---

## 5. C4: Component view

Zooming into the layers, the principal components and the direction of their dependencies:

```mermaid
graph TD
    subgraph ui["ui/ (driving adapters)"]
        MW[MainWindow]
        GRID[DataGridView + DatasetTableModel]
        ISSUES[IssuesPanel]
        DIFF[DiffViewer]
        CTRL[Controllers]
    end

    subgraph application["application/ (use cases)"]
        SESS[SessionService]
        IMP[ImportService]
        VAL[ValidationService]
        FIX[FixService]
        SCH[SchemaService]
        DUP[DuplicateService]
        HS[HealthScoreService]
        DIFFS[DiffService]
        EXP[ExportService]
        PLG[PluginService]
        TM[TaskManager]
    end

    subgraph domain["domain/ (pure core)"]
        ENT[Entities & VOs:<br/>Dataset, Issue, Fix, Severity,<br/>RuleResult, Schema, HealthScore, Session]
        PORTS[Ports Protocols:<br/>Parser, Rule, Fixer, Exporter,<br/>SchemaValidator, RuleRegistry,<br/>ConfigStore, SessionStore, Logger]
        ENGINE[Rule engine planner + scoring + diff logic]
    end

    subgraph infrastructure["infrastructure/ (driven adapters)"]
        PARSERS[parsers: CSV/XLSX/XLS/JSON/XML]
        EXPORTERS[exporters: CSV/XLSX/JSON/XML]
        CFG[QSettingsConfigStore]
        STORE[FileSessionStore + autosave journal]
        LOG[RotatingFileLogger]
        DS[ArrowDataset backing store]
    end

    CTRL --> SESS & IMP & VAL & FIX & SCH & DUP & HS & DIFFS & EXP & PLG
    MW --> CTRL
    GRID --> SESS
    ISSUES --> VAL
    DIFF --> DIFFS

    SESS & IMP & VAL & FIX & SCH & DUP & HS & DIFFS & EXP & PLG --> PORTS
    SESS & IMP & VAL & FIX & SCH & DUP & HS & DIFFS & EXP --> ENT
    VAL & DUP & HS --> ENGINE
    IMP --> TM
    VAL --> TM

    PARSERS & EXPORTERS & CFG & STORE & LOG & DS -.implement.-> PORTS
```

The crucial readability test: **arrows from `application/` and `infrastructure/` both point at `domain/`. No arrow points outward from `domain/`.**

---

## 6. The four layers

### 6.1 `domain/` — the pure core

The innermost ring. Contains entities, value objects, enums, the port Protocols, the rule-execution planning logic, scoring math, the structured-diff algorithm, and typed domain exceptions.

**Hard constraints:**

- Imports **only** the Python standard library and `typing`. No Qt, no pandas, no pyarrow, no openpyxl, no `lxml`, no file/socket/network I/O.
- Pure and deterministic. No global mutable state, no clocks/randomness baked into rule logic (any needed time is injected).
- Defines *what* must be done (ports), never *how* (adapters).

Why this matters: the domain is the most valuable, longest-lived asset. Keeping it dependency-free makes it trivially unit-testable, fast to import, portable, and immune to churn in third-party libraries. See [02-domain-model.md](02-domain-model.md).

### 6.2 `application/` — use cases

The orchestration ring. Each service implements one cohesive set of use cases (open a session, validate, fix, export, …). Services:

- Depend on **domain ports**, received via constructor injection.
- Hold application state that is not pure domain (e.g., the current `Session`, undo/redo stacks, in-flight tasks).
- Coordinate the `TaskManager` to run heavy work on workers.
- Translate domain exceptions into result objects / signals consumable by the UI.
- Never import `ui/` or `infrastructure/` concrete modules. See [03-application-services.md](03-application-services.md).

### 6.3 `infrastructure/` — driven adapters

The technology ring. Concrete implementations of the domain ports: the streaming parsers, the exporters, the `QSettings`-backed `ConfigStore`, the file-backed `SessionStore` with write-ahead journaling, the rotating-file `Logger`, and the Arrow-backed `Dataset` store. This is the **only** place format-specific and library-specific code lives. See [../03-engine/09-parsers.md](../03-engine/09-parsers.md), [10-configuration.md](10-configuration.md), [08-crash-recovery.md](08-crash-recovery.md), [07-error-handling-and-logging.md](07-error-handling-and-logging.md).

### 6.4 `ui/` — driving adapters

The presentation ring (PySide6 / Qt Widgets). Contains `MainWindow`, the `QAbstractItemModel` implementations that adapt a `Dataset` to Qt views, panels (issues, health, action history), the diff viewer, and thin controllers that translate user gestures into service calls and service results into view updates. The UI depends on `application/` only — never on `infrastructure/`. See [../05-ui-ux/01-ui-architecture.md](../05-ui-ux/01-ui-architecture.md).

---

## 7. The dependency rule

The single most important rule in the codebase:

> **Source-code dependencies point inward only. Nothing in an inner layer may name anything in an outer layer.**

Allowed import directions:

| From ↓ / May import → | `domain` | `application` | `infrastructure` | `ui` | stdlib | 3rd-party libs |
|-----------------------|:--------:|:-------------:|:----------------:|:----:|:------:|:--------------:|
| `domain`              |    —     |       ✗       |        ✗         |  ✗   |   ✓    | ✗ (heavy)¹     |
| `application`         |    ✓     |       —²      |        ✗         |  ✗   |   ✓    | ✗³             |
| `infrastructure`      |    ✓     |       ✗       |        —         |  ✗   |   ✓    | ✓              |
| `ui`                  |    ✓⁴    |       ✓       |        ✗         |  —   |   ✓    | ✓ (Qt)         |
| `main.py`             |    ✓     |       ✓       |        ✓         |  ✓   |   ✓    | ✓              |

¹ Domain may import only stdlib + `typing`. No pandas/Qt/lxml/etc.
² Services may import sibling services sparingly; prefer composition through the composition root. Cross-service calls go through injected interfaces where practical.
³ Application avoids heavy third-party libraries; it works against ports. Lightweight pure libs are tolerated case-by-case.
⁴ The UI imports domain **types** (e.g., `Issue`, `Severity`, `Dataset`) for typing and display but never instantiates infrastructure.

Dependency inversion makes inward-pointing dependencies possible across the I/O boundary: `application` needs to parse a file, but it depends on the **`Parser` port (in domain)**, while the concrete `CsvParser` (in infrastructure) depends inward on that same port. The arrow between application and parser is thus inverted to both point at the domain abstraction.

---

## 8. Ports and adapters catalog

Ports are Protocols declared in `domain/ports.py`. Adapters implement them in `infrastructure/`. The full, field-level interface catalog lives in [../06-development/03-data-models-and-interfaces.md](../06-development/03-data-models-and-interfaces.md); this is the index.

| Port (domain) | Responsibility | Primary adapter(s) (infrastructure) | Consumed by (application) |
|---------------|----------------|-------------------------------------|---------------------------|
| `Parser` | Stream a source file into a `Dataset` | `CsvParser`, `XlsxParser`, `XlsParser`, `JsonParser`, `XmlParser` | `ImportService` |
| `Rule` | Detect issues over a dataset/chunk | Built-in + plugin rule objects | `ValidationService` |
| `Fixer` | Produce reversible `FixCommand`s for a rule's issues | Built-in + plugin fixers | `FixService` |
| `Exporter` | Stream a dataset to an output format | `CsvExporter`, `XlsxExporter`, `JsonExporter`, `XmlExporter` | `ExportService` |
| `SchemaValidator` | Validate a dataset against a `Schema` | `DefaultSchemaValidator` | `SchemaService` |
| `RuleRegistry` | Register/look up rules, fixers, parsers, exporters, schemas | `InMemoryRuleRegistry` | `PluginService`, `ValidationService` |
| `ConfigStore` | Typed persistent preferences | `QSettingsConfigStore` | most services + UI |
| `SessionStore` | Persist/restore sessions + autosave journal | `FileSessionStore` | `SessionService` |
| `Logger` | Structured, leveled logging | `RotatingFileLogger` | all layers (via port) |

---

## 9. Request flow: open file → validate

A canonical control + data flow, end to end. This illustrates how a user gesture crosses every layer and returns without ever blocking the UI thread.

```mermaid
sequenceDiagram
    autonumber
    actor U as User
    participant V as ui/ (MainWindow + Controller)
    participant SS as application/SessionService
    participant IS as application/ImportService
    participant TM as application/TaskManager
    participant W as QThread Worker
    participant P as infrastructure/Parser (adapter)
    participant DS as domain/Dataset (Arrow-backed)
    participant VS as application/ValidationService
    participant RR as domain/RuleRegistry
    participant M as ui/DatasetTableModel + IssuesPanel

    U->>V: Ctrl+O, choose file
    V->>SS: open_file(path, options)
    SS->>IS: import_file(path, options)
    IS->>TM: submit(ImportTask) — cancellable
    TM->>W: start worker on QThread
    W->>P: parse(path, options) → stream chunks
    P->>DS: append chunk (Arrow columns)
    W-->>TM: progress(int) signals
    TM-->>V: progress forwarded to status bar
    W-->>TM: finished(Dataset)
    TM-->>SS: Dataset ready (main thread)
    SS->>M: bind Dataset to DatasetTableModel
    M-->>U: grid renders (row-window virtualized)

    Note over V,VS: Validation kicks off (auto or on demand)
    V->>VS: validate(active_profile)
    VS->>RR: resolve enabled rules + plan execution
    VS->>TM: submit(ValidationTask)
    TM->>W: run rule engine over chunks
    W-->>TM: issuesBatch(list[Issue]) per batch
    TM-->>VS: batches forwarded
    VS-->>M: append issues incrementally
    M-->>U: IssuesPanel fills as results stream in (< 2s to first issues)
    W-->>TM: finished(RuleResult summary)
    TM-->>VS: final summary → HealthScoreService update
```

Salient properties demonstrated:

- **The UI never touches a parser or a file directly.** It calls `SessionService`; everything else is mediated.
- **Heavy work is on a worker thread**; the UI receives only signals (`progress`, `issuesBatch`, `finished`, `failed`).
- **Issues stream in batches** so the panel fills incrementally — the "first issues < 2s" performance target.
- **Cancellation** is cooperative: the worker checks a cancellation token between chunks. See [05-concurrency-and-threading.md](05-concurrency-and-threading.md).
- **The `Dataset`** is a domain abstraction; the UI model adapts it; the Arrow backing store is hidden in infrastructure.

---

## 10. Module / package map

The on-disk package layout (authoritative detail in [../06-development/01-folder-structure.md](../06-development/01-folder-structure.md)):

```
importdoctor/
├── main.py                      # composition root; Qt event loop entry point
├── domain/                      # PURE — stdlib + typing only
│   ├── __init__.py
│   ├── models.py                # Dataset(Protocol), Issue, Fix/FixCommand, Severity,
│   │                            #   RuleResult, Schema, HealthScore, Session, CellRef, etc.
│   ├── ports.py                 # Parser, Rule, Fixer, Exporter, SchemaValidator,
│   │                            #   RuleRegistry, ConfigStore, SessionStore, Logger
│   ├── rules/                   # Rule CONTRACTS + pure rule logic + engine planner
│   │   ├── engine.py            # execution planner (per-chunk vs full-pass), scheduler
│   │   └── builtin/             # pure built-in rule detectors (no I/O)
│   ├── scoring.py               # health-score math (pure)
│   ├── diffing.py               # structured changeset computation (pure)
│   └── errors.py                # ParseError, UnsupportedFormatError, ValidationError, …
├── application/                 # use-case services + TaskManager
│   ├── session_service.py
│   ├── import_service.py
│   ├── validation_service.py
│   ├── fix_service.py           # owns undo/redo stacks
│   ├── schema_service.py
│   ├── duplicate_service.py
│   ├── health_score_service.py
│   ├── diff_service.py
│   ├── export_service.py
│   ├── plugin_service.py
│   └── task_manager.py          # QThread worker orchestration + cancellation
├── infrastructure/              # driven adapters (heavy libs live HERE)
│   ├── parsers/                 # csv_parser.py, xlsx_parser.py, xls_parser.py,
│   │                            #   json_parser.py, xml_parser.py
│   ├── exporters/               # csv/xlsx/json/xml exporters
│   ├── dataset/                 # arrow_dataset.py — Arrow-backed Dataset impl
│   ├── config/                  # qsettings_config_store.py
│   ├── session/                 # file_session_store.py + autosave journal
│   ├── logging/                 # rotating_file_logger.py
│   └── registry/                # in_memory_rule_registry.py + entry-point discovery
├── ui/                          # PySide6 driving adapters (main thread)
│   ├── main_window.py
│   ├── models/                  # dataset_table_model.py (QAbstractItemModel), etc.
│   ├── views/                   # data_grid, issues_panel, health_panel, diff_viewer,
│   │                            #   action_history, command_palette
│   ├── controllers/             # translate gestures ↔ service calls
│   └── theme/                   # QSS, design tokens, light/dark themes
└── sdk/                         # versioned Plugin SDK (stable public interfaces)
```

The `sdk/` package re-exports the stable subset of `domain/` ports + base classes + the manifest schema for third-party authors. See [../04-plugins/02-plugin-sdk.md](../04-plugins/02-plugin-sdk.md).

---

## 11. The composition root

`main.py` is the **only** module permitted to import concrete types from all layers. Its job is to assemble the object graph and start the event loop. It performs no business logic. The full pattern, lifetimes, and wiring pseudocode are in [04-dependency-injection.md](04-dependency-injection.md); the summary:

1. Read configuration via `QSettingsConfigStore` and construct the `Logger`.
2. Construct the `RuleRegistry`; trigger built-in self-registration (import side effects) and plugin discovery via `PluginService` (entry points).
3. Construct infrastructure adapters (parsers, exporters, session store, dataset factory).
4. Construct application services, injecting the ports each one needs (constructor injection).
5. Construct the `TaskManager` and the UI (`MainWindow`), injecting the services.
6. `app.exec()` — run the Qt event loop.

Because all concrete bindings live here, swapping an adapter (e.g., a fake parser in a test, or a future SQLite session store) requires changing only the composition root — never a service or the UI.

---

## 12. Boundary enforcement (import-lint)

The dependency rule is **mechanically enforced** so it cannot rot. An `import-lint` check runs in CI and as a pytest test. See [../07-quality/01-testing-strategy.md](../07-quality/01-testing-strategy.md) and [../07-quality/03-ci-cd.md](../07-quality/03-ci-cd.md).

The check declares the allowed dependency graph and fails the build on any violation. Conceptually (using a contracts tool such as `import-linter`, or an equivalent AST scan):

```ini
# importlinter contract sketch (illustrative)
[importlinter]
root_package = importdoctor

[importlinter:contract:layers]
name = Import Doctor layered architecture
type = layers
layers =
    importdoctor.ui
    importdoctor.application
    importdoctor.domain
# infrastructure is validated by a separate "forbidden" contract:

[importlinter:contract:domain-is-pure]
name = domain imports nothing heavy
type = forbidden
source_modules = importdoctor.domain
forbidden_modules =
    PySide6
    pandas
    pyarrow
    openpyxl
    xlrd
    ijson
    lxml
    importdoctor.application
    importdoctor.infrastructure
    importdoctor.ui

[importlinter:contract:application-no-infra-or-ui]
name = application depends only inward
type = forbidden
source_modules = importdoctor.application
forbidden_modules =
    importdoctor.infrastructure
    importdoctor.ui
    PySide6

[importlinter:contract:ui-no-infra]
name = ui must not touch infrastructure
type = forbidden
source_modules = importdoctor.ui
forbidden_modules = importdoctor.infrastructure
```

Additionally a **`domain` import smoke test** asserts that importing `importdoctor.domain` does not transitively import Qt/pandas/etc. (e.g., by inspecting `sys.modules` after a clean import in a subprocess). This catches accidental heavy imports that a static contract might miss.

A violation is a **build-breaking error**, not a warning. The architecture is therefore an invariant, not a guideline.

---

## 13. Cross-cutting concerns map

Concerns that span multiple layers, and where each is owned/addressed:

| Concern | Owner / mechanism | Layer(s) touched | Reference |
|---------|-------------------|------------------|-----------|
| **Concurrency / threading** | `TaskManager` + `Worker(QObject)` on `QThread`; signals across threads | application ↔ ui | [05-concurrency-and-threading.md](05-concurrency-and-threading.md) |
| **Large-file streaming** | Chunked parsers, Arrow `Dataset`, spill/mmap, UI virtualization | infrastructure + domain abstraction + ui | [06-large-file-streaming.md](06-large-file-streaming.md) |
| **Error handling** | Typed domain exceptions caught at service boundary → plain-language dialogs | domain → application → ui | [07-error-handling-and-logging.md](07-error-handling-and-logging.md) |
| **Logging** | `Logger` port; rotating file handler adapter; structured context | all (via port) | [07-error-handling-and-logging.md](07-error-handling-and-logging.md) |
| **Configuration** | `ConfigStore` port; `QSettings` adapter; typed accessors | infrastructure + consumers | [10-configuration.md](10-configuration.md) |
| **Crash recovery** | Write-ahead journaling via `SessionStore`; atomic temp+rename | application + infrastructure | [08-crash-recovery.md](08-crash-recovery.md) |
| **Session management** | `SessionService` + `Session` entity + `SessionStore` | application + domain + infra | [09-session-management.md](09-session-management.md) |
| **Security / privacy** | Network blocked by default; local-only crash reports; offline guarantee | all | [11-security-and-privacy.md](11-security-and-privacy.md) |
| **Plugin extensibility** | `PluginService` + entry points + `RuleRegistry` + SDK | application + domain + infra | [../04-plugins/01-plugin-architecture.md](../04-plugins/01-plugin-architecture.md) |
| **Theming / design tokens** | QSS + tokens; runtime switch persisted via `ConfigStore` | ui | [../05-ui-ux/02-design-system-and-theming.md](../05-ui-ux/02-design-system-and-theming.md) |
| **Cancellation** | Cancellation tokens checked between chunks | application + infrastructure | [05-concurrency-and-threading.md](05-concurrency-and-threading.md) |

Cross-cutting concerns are deliberately implemented as **ports** (Logger, ConfigStore, SessionStore) rather than ambient singletons, so they remain injectable and testable and never violate the dependency rule.

---

## 14. Failure modes and edge cases

| Scenario | Architectural handling |
|----------|------------------------|
| Unsupported / corrupt file | `Parser` raises `UnsupportedFormatError`/`ParseError`; caught at `ImportService` boundary; worker emits `failed(error)`; UI shows actionable dialog; full trace logged. |
| File larger than memory | Streaming parse + Arrow columnar store + spill/mmap; never loads whole file. UI virtualizes rows. |
| Plugin raises on load | `PluginService` isolates the failure (try/except per plugin), logs a `PluginError`, disables that plugin, app continues. |
| Long-running validation | Runs on a worker; cancellable; issues stream in batches; UI stays responsive. |
| Abnormal exit mid-edit | Autosave journal flushed per committed transaction; on restart, offer restore. |
| Two services need each other | Wire via the composition root; avoid cyclic service imports; prefer narrow injected interfaces. |
| Network attempt by core code | Disallowed by design; only the auto-update path may reach the network, and it is user-controllable. |

---

## 15. Open questions / future

- **Multi-document / tabbed sessions:** the current model assumes one active `Session` per window; multi-tab may require a session-collection coordinator above `SessionService`.
- **Out-of-core AI plugin:** ADR-001 forbids AI in the core; a future optional plugin could add suggestion capabilities strictly outside the deterministic path.
- **Alternative session store:** `SessionStore` is a port; a future SQLite-backed implementation could replace `FileSessionStore` with zero changes above infrastructure.
- **Worker pool sizing:** current model is a small pool; adaptive sizing based on file size / CPU count is a future refinement (see [06-large-file-streaming.md](06-large-file-streaming.md)).
