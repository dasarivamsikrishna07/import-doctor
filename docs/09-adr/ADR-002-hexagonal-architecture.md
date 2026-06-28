# ADR-002: Hexagonal Architecture (Ports & Adapters)

**Status:** Accepted
**Date:** 2026-06-28
**Related:** [ADR-001-no-ai-in-core.md](ADR-001-no-ai-in-core.md), [ADR-003-plugin-entrypoints.md](ADR-003-plugin-entrypoints.md), [ADR-004-parsing-libraries.md](ADR-004-parsing-libraries.md), [ADR-005-threading-model.md](ADR-005-threading-model.md), [../02-architecture/01-architecture-overview.md](../02-architecture/01-architecture-overview.md), [../02-architecture/02-domain-model.md](../02-architecture/02-domain-model.md), [../02-architecture/04-dependency-injection.md](../02-architecture/04-dependency-injection.md), [../06-development/01-folder-structure.md](../06-development/01-folder-structure.md)

## Context

Import Doctor is a long-lived commercial desktop application with:

- multiple **interchangeable infrastructure concerns** — several parsers (CSV/XLSX/XLS/JSON/XML),
  exporters, storage backends, and a GUI toolkit (PySide6);
- a **third-party plugin ecosystem** that must extend the system without touching its core
  ([ADR-003](ADR-003-plugin-entrypoints.md));
- a strict **offline + deterministic core** mandate ([ADR-001](ADR-001-no-ai-in-core.md));
- demanding **testability** needs (per-rule unit tests, service tests with fakes, golden-file
  regression, UI smoke).

A conventional layered/UI-centric design tends to leak framework and I/O concerns (Qt, pandas,
file/network) into business logic, making the core hard to test, hard to reuse, and easy to
violate (e.g., accidentally importing Qt or doing I/O in a rule). We need an architecture that
**protects a pure, framework-free core** and makes infrastructure swappable.

## Decision

**Adopt Hexagonal Architecture (Ports & Adapters) with a strict, CI-enforced dependency rule.**

### Layers and dependency direction (inward only)

```
        ┌─────────────────────────────────────────────────────────┐
        │  infrastructure/  (adapters: parsers, exporters,         │
        │   QSettings ConfigStore, file SessionStore, logging,     │
        │   license verifier, updater)                             │
        │        implements domain ports; depends INWARD          │
        │   ┌─────────────────────────────────────────────────┐   │
        │   │  ui/  (PySide6 Qt Widgets, models, views)        │   │
        │   │        depends on application/                    │   │
        │   │   ┌─────────────────────────────────────────┐    │   │
        │   │   │  application/  (services: Validation,     │   │   │
        │   │   │   Fix, Diff, Session, Export, License…)   │   │   │
        │   │   │      orchestrates domain via ports        │   │   │
        │   │   │   ┌─────────────────────────────────┐     │   │   │
        │   │   │   │  domain/  (PURE core)            │     │   │   │
        │   │   │   │  Dataset, Issue, Fix, Rule,      │     │   │   │
        │   │   │   │  ports.py, rule engine, health…  │     │   │   │
        │   │   │   └─────────────────────────────────┘     │   │   │
        │   │   └─────────────────────────────────────────┘    │   │
        │   └─────────────────────────────────────────────────┘   │
        └─────────────────────────────────────────────────────────┘
            main.py = composition root (knows all concretes, wires DI)
```

**The dependency rule:** source dependencies point **inward only**.
`ui/ → application/ → domain/`. `infrastructure/` implements `domain/` ports and depends inward.

1. **`domain/` is pure.** It imports **nothing heavy** — no Qt, no pandas/pyarrow, no file or
   network I/O, no logging frameworks. Only the Python stdlib + typing. The domain defines the
   model (`Dataset` as a `Protocol`, `Issue`, `Fix`/`FixCommand`, `Severity`, `RuleResult`,
   `Schema`, `HealthScore`, `Session`) and the **ports** (`Parser`, `Rule`, `Fixer`, `Exporter`,
   `SchemaValidator`, `RuleRegistry`, `ConfigStore`, `SessionStore`, `Logger`) in
   `domain/ports.py`. See [../02-architecture/02-domain-model.md](../02-architecture/02-domain-model.md).
2. **Ports are interfaces (Protocols/ABCs) owned by the domain.** Infrastructure provides
   concrete **adapters** implementing them.
3. **`application/` services** orchestrate use cases by depending only on domain ports and
   models — never on concrete adapters or Qt.
4. **`ui/` (PySide6)** depends on application services; it never reaches into infrastructure or
   embeds business logic.
5. **`main.py` is the only composition root.** It knows all concrete types, builds the
   `RuleRegistry`, performs **constructor (manual) dependency injection** — no DI framework, a
   simple container/factory — creates the main window, and runs the Qt event loop. See
   [../02-architecture/04-dependency-injection.md](../02-architecture/04-dependency-injection.md).
6. **Enforcement:** an **import-lint test in CI** asserts the dependency rule (e.g., `domain/`
   imports no Qt/pandas/I/O; inner layers never import outer ones). Violations fail the build.

### Illustrative ports

```python
# domain/ports.py  (illustrative — Protocols, no implementations)
class Parser(Protocol):
    def can_parse(self, source: SourceRef) -> bool: ...
    def parse(self, source: SourceRef, opts: ParseOptions,
              cancel: CancelToken) -> Dataset: ...

class Rule(Protocol):
    rule_id: str
    def evaluate(self, ds: Dataset, ctx: RuleContext) -> Iterable[Issue]: ...

class Fixer(Protocol):
    rule_id: str
    def fix(self, ds: Dataset, issue: Issue) -> FixCommand: ...

class Exporter(Protocol):
    def export(self, ds: Dataset, target: TargetRef,
               opts: ExportOptions, cancel: CancelToken) -> None: ...
```

## Consequences

**Positive**

- **Pure, fast, trivially testable core:** domain logic runs without Qt, files, or networks;
  per-rule unit tests and service tests use **fake ports**. Directly enables the testing strategy
  ([../07-quality/01-testing-strategy.md](../07-quality/01-testing-strategy.md)).
- **Swappable infrastructure:** new parsers/exporters/storage/GUI can be added or replaced by
  writing adapters — no core changes. This is the same seam the **plugin system** uses
  ([ADR-003](ADR-003-plugin-entrypoints.md)).
- **Determinism & offline are structurally protected:** with no I/O/AI allowed in the core, the
  guarantees of [ADR-001](ADR-001-no-ai-in-core.md) and privacy
  ([../02-architecture/11-security-and-privacy.md](../02-architecture/11-security-and-privacy.md))
  are enforced by the dependency rule, not just convention.
- **Clear ownership of complexity:** parsing-library specifics ([ADR-004](ADR-004-parsing-libraries.md))
  and threading specifics ([ADR-005](ADR-005-threading-model.md)) live in adapters/the
  application layer, never in the domain.

**Negative / trade-offs**

- **More indirection / boilerplate:** ports + adapters + DI wiring add files and ceremony versus a
  monolith. Mitigated by manual DI (no framework) and clear folder conventions
  ([../06-development/01-folder-structure.md](../06-development/01-folder-structure.md)).
- **Discipline required:** the dependency rule is easy to violate accidentally; mitigated by the
  CI import-lint gate.
- **Mapping cost:** translating between adapter-native shapes (pandas/Arrow tables, openpyxl rows)
  and the domain `Dataset` abstraction has a cost; justified by isolation and the streaming design
  ([../02-architecture/06-large-file-streaming.md](../02-architecture/06-large-file-streaming.md)).

**Neutral**

- `Dataset` as a `Protocol` hides the Arrow-backed store from the core, so performance work in
  infrastructure doesn't leak into domain code.

## Alternatives considered

| Alternative | Why rejected |
|-------------|--------------|
| **Traditional layered / UI-centric (MVC tied to Qt)** | Business logic leaks into Qt; hard to test without a GUI; brittle to toolkit changes; plugins would couple to the UI. |
| **Big ball of mud / monolithic modules** | Fast initially, unmaintainable at this scope; impossible to guarantee pure deterministic core or clean plugin seams. |
| **Clean Architecture (full, with many concentric layers)** | Same spirit; we adopt its dependency rule but keep a leaner 4-layer hexagonal shape to limit boilerplate. |
| **Framework-driven DI container** | Adds a dependency and magic; a simple manual container/factory in `main.py` suffices and stays explicit. |
| **Domain depends on pandas/Arrow directly** | Would couple the core to heavy libs, break purity/testability, and prevent swapping the backing store. Rejected; `Dataset` is a Protocol. |
