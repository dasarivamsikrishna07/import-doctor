# Import Doctor — Documentation (Single Source of Truth)

**Status:** Draft v1.0
**Last updated:** 2026-06-28

Import Doctor is an **offline-first, cross-platform desktop Data Quality Platform** that
imports, validates, and repairs **CSV, Excel (XLSX/XLS), JSON, and XML** files and exports
clean output — with **no data leaving the machine** and **no AI in the core engine**.

This `/docs` tree is the authoritative specification for the entire project. **No application
code is written until these documents are complete.** All implementation must conform to
these specs; when code and docs disagree, the docs are corrected first, then the code.

---

## How to read this

Start at **00-overview** → **01-requirements** → **02-architecture**, then the engine, UI,
plugin, development, quality, and delivery sections. Architecture Decision Records (ADRs) in
**09-adr** capture the rationale behind the binding technical choices.

## Document index

### 00 — Overview
- [Product Vision](00-overview/01-product-vision.md)
- [Glossary](00-overview/02-glossary.md)
- [Personas & Use Cases](00-overview/03-personas-and-use-cases.md)

### 01 — Requirements
- [Functional Requirements](01-requirements/01-functional-requirements.md)
- [Non-Functional Requirements](01-requirements/02-non-functional-requirements.md)
- [Supported Formats](01-requirements/03-supported-formats.md)

### 02 — Architecture
- [Architecture Overview](02-architecture/01-architecture-overview.md)
- [Domain Model](02-architecture/02-domain-model.md)
- [Application Services](02-architecture/03-application-services.md)
- [Dependency Injection](02-architecture/04-dependency-injection.md)
- [Concurrency & Threading](02-architecture/05-concurrency-and-threading.md)
- [Large File Streaming](02-architecture/06-large-file-streaming.md)
- [Error Handling & Logging](02-architecture/07-error-handling-and-logging.md)
- [Crash Recovery](02-architecture/08-crash-recovery.md)
- [Session Management](02-architecture/09-session-management.md)
- [Configuration](02-architecture/10-configuration.md)
- [Security & Privacy](02-architecture/11-security-and-privacy.md)

### 03 — Engine
- [Rule Engine](03-engine/01-rule-engine.md)
- [Validation Rules Catalog](03-engine/02-validation-rules-catalog.md)
- [Duplicate Detection](03-engine/03-duplicate-detection.md)
- [Schema Validation](03-engine/04-schema-validation.md)
- [Health Score](03-engine/05-health-score.md)
- [Fix Engine](03-engine/06-fix-engine.md)
- [Undo / Redo](03-engine/07-undo-redo.md)
- [Diff Engine](03-engine/08-diff-engine.md)
- [Parsers](03-engine/09-parsers.md)
- [Export Engine](03-engine/10-export-engine.md)

### 04 — Plugins
- [Plugin Architecture](04-plugins/01-plugin-architecture.md)
- [Plugin SDK](04-plugins/02-plugin-sdk.md)
- [Plugin Lifecycle & Security](04-plugins/03-plugin-lifecycle-and-security.md)
- [Example Plugins](04-plugins/04-example-plugins.md)

### 05 — UI / UX
- [UI Architecture](05-ui-ux/01-ui-architecture.md)
- [Design System & Theming](05-ui-ux/02-design-system-and-theming.md)
- [Screens & Layouts](05-ui-ux/03-screens-and-layouts.md)
- [Keyboard Shortcuts](05-ui-ux/04-keyboard-shortcuts.md)
- [Accessibility](05-ui-ux/05-accessibility.md)
- [Diff Viewer UI](05-ui-ux/06-diff-viewer-ui.md)

### 06 — Development
- [Folder Structure](06-development/01-folder-structure.md)
- [Coding Standards](06-development/02-coding-standards.md)
- [Data Models & Interfaces](06-development/03-data-models-and-interfaces.md)

### 07 — Quality
- [Testing Strategy](07-quality/01-testing-strategy.md)
- [Performance & Benchmarks](07-quality/02-performance-and-benchmarks.md)
- [CI / CD](07-quality/03-ci-cd.md)

### 08 — Delivery
- [Packaging & Distribution](08-delivery/01-packaging-and-distribution.md)
- [Auto-Update](08-delivery/02-auto-update.md)
- [Licensing](08-delivery/03-licensing.md)
- [Release Roadmap](08-delivery/04-release-roadmap.md)

### 09 — Architecture Decision Records
- [ADR-001 — No AI in Core](09-adr/ADR-001-no-ai-in-core.md)
- [ADR-002 — Hexagonal Architecture](09-adr/ADR-002-hexagonal-architecture.md)
- [ADR-003 — Plugin Entry Points](09-adr/ADR-003-plugin-entrypoints.md)
- [ADR-004 — Parsing Libraries](09-adr/ADR-004-parsing-libraries.md)
- [ADR-005 — Threading Model](09-adr/ADR-005-threading-model.md)

---

## Binding decisions (summary)

| Area | Decision |
|------|----------|
| Language | Python 3.12+, fully type-hinted, `mypy --strict` |
| UI | PySide6 (Qt 6 Widgets, Model/View) |
| Architecture | Hexagonal (Ports & Adapters); domain core is pure |
| Formats | CSV/TSV, XLSX/XLS, JSON (+JSONL), XML — all streaming |
| Concurrency | Qt main thread + QThread workers, cancellable, batched results |
| Plugins | `importlib.metadata` entry points + versioned Plugin SDK |
| Engine | Deterministic rule engine; reversible fix commands; no AI (ADR-001) |
| Persistence | Sessions + write-ahead crash recovery; `QSettings` config |
| Privacy | Fully offline; no telemetry; only optional signed update check |
| Packaging | PyInstaller → Windows / macOS / Linux |
| Licensing | Offline signed license keys; perpetual + trial |

See the [ADRs](09-adr/) for rationale.
