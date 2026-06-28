# Claude Development Rules

**Document:** 20-claude-development-rules.md
**Status:** Draft v1.0
**Last updated:** 2026-06-28
**Related:** [README.md](README.md), [02-architecture/01-architecture-overview.md](02-architecture/01-architecture-overview.md), [02-architecture/02-domain-model.md](02-architecture/02-domain-model.md), [09-adr/ADR-001-no-ai-in-core.md](09-adr/ADR-001-no-ai-in-core.md), [09-adr/ADR-002-hexagonal-architecture.md](09-adr/ADR-002-hexagonal-architecture.md), [06-development/02-coding-standards.md](06-development/02-coding-standards.md)

## Purpose

This document is the binding set of guardrails that any AI coding assistant (Claude Code) MUST follow when implementing **Import Doctor** from its specification suite. It exists to keep AI-generated code faithful to the locked architecture, the product invariants, and the quality bar. These are rules, not suggestions: when a change would violate a rule here, the change is wrong — stop and reconcile with the spec before proceeding.

This is the governance layer. The `/docs` suite describes *what* and *how* the system is designed; this document describes *the constraints you operate under* while turning that design into code.

---

## Table of Contents

1. [Prime Directive](#1-prime-directive)
2. [Architectural Guardrails (Hard Rules)](#2-architectural-guardrails-hard-rules)
3. [Non-Negotiable Product Invariants](#3-non-negotiable-product-invariants)
4. [Code Quality Rules](#4-code-quality-rules)
5. [Workflow Rules](#5-workflow-rules)
6. [The "Never Do" List](#6-the-never-do-list)
7. [Extending the System (Plugins, Not Forks)](#7-extending-the-system-plugins-not-forks)
8. [Definition of Done](#8-definition-of-done)
9. [Per-PR Review Checklist](#9-per-pr-review-checklist)
10. [Task → Spec Pointer Table](#10-task--spec-pointer-table)

---

## 1. Prime Directive

**The `/docs` suite is the single source of truth.**

1. **Read before you write.** Before writing or modifying any code for a feature, read the relevant specification document(s) for that feature in full. Use the [Task → Spec Pointer Table](#10-task--spec-pointer-table) to find them. Do not infer behavior from memory, from other implementations, or from "how this is usually done."
2. **Spec wins over code.** If the code and the spec disagree, the spec is authoritative. Do not silently make the code match your assumptions.
3. **Fix the spec first.** If the spec is wrong, ambiguous, or incomplete, *stop and fix the spec* (or flag it for a human decision) **before** writing code against it. Code is never allowed to quietly diverge from documentation. When behavior changes, the docs change in the same change set.
4. **Use canonical names exactly.** Every type, port, service, entry-point group, and term has a locked canonical name in the brief and spec suite (`Dataset`, `Issue`, `Fix`/`FixCommand`, `RuleRegistry`, `Parser`, `Rule`, `Fixer`, `Exporter`, `TaskManager`, `FixService`, `importdoctor.rules`, etc.). Match them character-for-character. Consistency across the suite is paramount.
5. **No scope creep.** Implement what the spec specifies. Do not add features, dependencies, or abstractions that are not called for. Do not gold-plate.

---

## 2. Architectural Guardrails (Hard Rules)

Import Doctor is a **Hexagonal (Ports & Adapters)** application. The following rules are mechanically enforceable and several are checked in CI (import-lint). Violating them fails the build.

### 2.1 The Dependency Rule (inward only)

Dependencies point **INWARD only**:

```
  ui/  ──▶  application/  ──▶  domain/   ◀── infrastructure/
 (PySide6)   (services)        (pure)        (adapters)
```

- `ui/` may depend on `application/` and `domain/`.
- `application/` may depend on `domain/` only.
- `infrastructure/` implements `domain/` ports and depends inward (`domain/`, and `application/` where a service contract requires it).
- `domain/` depends on **nothing in the project's outer layers** and **nothing heavy**.

**`domain/` imports NOTHING heavy.** No Qt/PySide6. No pandas. No pyarrow. No openpyxl/xlrd/ijson/lxml. No file I/O, no network, no `os`/`pathlib` file access, no logging handlers, no `QSettings`. The domain is pure, dependency-light, deterministic Python: dataclasses, enums, Protocols, and algorithms. If you need an external capability inside the domain, define a **port** (a Protocol in `domain/ports.py`) and let an adapter implement it.

> Enforced by the import-lint test in CI. Adding a forbidden import to `domain/` is an automatic failure.

### 2.2 Composition Root

- `main.py` is the **only** module that knows all concrete types. It builds the `RuleRegistry`, discovers plugins, wires dependency injection, creates the main window, and runs the Qt event loop.
- **Wiring lives only in the composition root.** Use **constructor injection**. Do not introduce a DI framework — a simple manual container/factory is the locked decision.
- No other module may instantiate concrete adapters to satisfy a port. Everywhere else, depend on the port (Protocol), receive the implementation via the constructor.
- No global singletons or service locators for wiring. No `import infrastructure.foo` inside `application/` or `domain/`.

### 2.3 UI Contains No Business Logic

- UI widgets are dumb. They render state and emit user intent. **All business logic lives in `application/` services and `domain/`.**
- No validation, fixing, parsing, scoring, diffing, or duplicate detection inside a widget. A widget calls a service; the service does the work.
- Use Model/View via `QAbstractItemModel`. Use row-window virtualization for large grids — never bind a million rows into a widget directly.

### 2.4 Threading: Never Block the UI Thread

- Qt UI code runs on the **main thread ONLY**.
- **All** parse/validate/fix/export/scan work runs on `QThread` workers: a `Worker(QObject)` moved to a `QThread`. Communicate via signals: `progress(int)`, `issuesBatch(list[Issue])`, `finished(...)`, `failed(error)`.
- The `TaskManager` owns workers and supports **cooperative cancellation** (a cancellation token checked between chunks). Validation **streams issues in batches** so the UI fills incrementally.
- Never perform blocking I/O, long loops, or heavy computation on the main thread. Never touch Qt widgets from a worker thread — marshal results back via signals.

### 2.5 Rules and Fixers Are Paired by `rule_id`

- Every `Rule` (detector) and its `Fixer` (repairer) share a single `rule_id`. They are registered together into the `RuleRegistry`.
- A rule that produces an `Issue` with a `suggested_fix` must have a corresponding fixer addressable by the same `rule_id`.
- Built-ins self-register via the `@register` decorator at import time. Do not hand-maintain a parallel registration list.

### 2.6 Every Mutation Is a Reversible `FixCommand`

- Every change to dataset content is expressed as a `FixCommand` with `old_value`, `new_value`, `label`, `apply()`, and `revert()`.
- Fixes apply to an **in-memory staging layer**, with explicit **Apply** vs **Discard**. `FixService` owns the undo/redo stacks. One bulk fix = one undoable **transaction**.
- Bulk operations require an **affected-count confirmation** and a **preview (diff + count)** before commit.

### 2.7 Never Mutate the User's Source File; Atomic Writes

- The original source file is **NEVER** mutated. All repair happens in memory / staging; output is produced only by the export engine to a destination the user chooses.
- All writes the app *does* perform (exports, autosave/journal, session files, config) use **atomic writes**: write to a temp file, fsync, then rename into place. Never write partial/truncated files over a good one.

### 2.8 Ports Are Contracts

- Define interfaces as Protocols in `domain/ports.py`: `Parser`, `Rule`, `Fixer`, `Exporter`, `SchemaValidator`, `RuleRegistry`, `ConfigStore`, `SessionStore`, `Logger`.
- Format-specific detail is confined to `infrastructure/parsers/` (and analogous adapter packages). The core never knows whether data came from CSV, XLSX, JSON, or XML — it sees a `Dataset`.

---

## 3. Non-Negotiable Product Invariants

These are product guarantees. They are not refactorable for convenience.

| # | Invariant | Rule |
|---|-----------|------|
| 1 | **Fully offline** | The core makes **no network calls**. The *only* permitted network call is the optional, user-controllable, signed auto-update check (see [08-delivery/02-auto-update.md](08-delivery/02-auto-update.md)). Everything else — parsing, validation, fixing, scoring, export, licensing — works with the network cable unplugged. |
| 2 | **No AI in the core engine (ADR-001)** | The validation/fix engine is fully deterministic and contains **no AI/ML model calls**. If AI is ever added, it lives in an optional out-of-core plugin and **never gates the core path**. See [09-adr/ADR-001-no-ai-in-core.md](09-adr/ADR-001-no-ai-in-core.md). |
| 3 | **Deterministic engine** | Same input → same issues → same fixes, every run, on every machine. No reliance on dict/set iteration order for output, wall-clock time, random seeds, locale-dependent behavior, or hash randomization for results. Sort before emitting where order matters. |
| 4 | **Bounded memory / streaming** | Large files are processed via chunked/streaming readers. Never load a whole large file into memory unnecessarily. Use the Arrow-backed columnar `Dataset`, spill/memory-map for very large files, and row-window virtualization in the UI. Performance target: open + validate 1M rows / ~500MB without UI freeze; first issues visible < 2s. |
| 5 | **Privacy / no telemetry** | No telemetry, no analytics, no phone-home, no usage beacons. Logs and crash reports are written **locally only**. License validation is local (signed asymmetric key) with no phone-home. |

If a requested change would weaken any invariant above, refuse and escalate. These are why the product exists.

---

## 4. Code Quality Rules

| Area | Rule |
|------|------|
| Language | Python **3.12+**. Use modern syntax (PEP 585/604: `list[str]`, `X | None`). |
| Typing | **Full type hints everywhere** (PEP 484). `mypy --strict` must pass with zero errors. No bare `Any` to dodge typing; no `# type: ignore` without a reason comment. |
| Lint/format | `ruff` clean and `black` clean (formatting and lint). No disabled rules without justification. |
| Import boundaries | **import-lint must pass.** Layer boundaries (Section 2.1) are enforced; do not weaken the import-lint config to make a violation "pass." |
| Docstrings | Public modules, classes, ports, services, rules, and fixers have docstrings explaining intent and contract. Rules document what they detect; fixers document what they change. |
| Naming | Canonical names from the brief/spec, exactly. Descriptive, no abbreviations that obscure meaning. |
| Errors | Use typed domain exceptions (`ParseError`, `UnsupportedFormatError`, `ValidationError`, `PluginError`, …). Catch at the **service boundary**; surface plain-language, actionable dialogs to users; log full detail. Never expose a raw stack trace to the user. |
| Plain language | `Issue.message` and all user-facing text are plain language for accountants/HR/analysts — not developer jargon. |
| Determinism in code | No `set`/`dict` ordering assumptions in output paths; sort explicitly. No `random` without a fixed, documented seed. No locale/timezone-dependent formatting in engine output. |

---

## 5. Workflow Rules

### 5.1 Spec-first, then tests, then implementation (TDD)

1. Read the relevant spec doc(s).
2. If the spec is insufficient, fix the spec first.
3. Write the tests (and golden fixtures) that encode the spec's expected behavior.
4. Implement until the tests pass.
5. Update any docs whose described behavior changed, in the same change set.

### 5.2 Small, focused changes

- One logical change per change set / PR. Do not bundle unrelated refactors with feature work.
- Prefer extending via the registry/plugin seams over editing core call sites.

### 5.3 Tests are mandatory, per artifact

- **Every rule, fixer, parser, and exporter ships with unit tests.**
- **Golden-file regression** per format: dirty input → expected clean output. Add a golden fixture for new behavior; update goldens deliberately (never blindly "accept new output").
- Services are tested with **fake ports** (no real I/O, no Qt). Domain and services have high coverage; UI has at least smoke tests via `pytest-qt`.
- Rules/fixers are tested for **reversibility** (`apply()` then `revert()` returns the original value) and **determinism**.

### 5.4 Documentation stays in sync

- When behavior, a config key, a port signature, an entry-point group, or a data model changes, update the corresponding doc in `/docs` in the same change. Stale docs are a defect.

### 5.5 Commits

- **Conventional Commits** (`feat:`, `fix:`, `refactor:`, `test:`, `docs:`, `chore:`, `perf:`, `build:`, `ci:`). Scope where helpful (e.g. `feat(rules): ...`). Imperative subject. Reference the spec doc affected when relevant.
- Do not commit secrets, credentials, large fixtures that belong in LFS, or generated artifacts.

---

## 6. The "Never Do" List

Each item below is an automatic rejection.

- **Never** add a cloud/network dependency or make a network call from the core (only the optional signed update check may touch the network).
- **Never** add AI/ML to the core engine path (ADR-001). No exceptions in core.
- **Never** put business logic in a widget. Widgets render and emit intent; services compute.
- **Never** import infrastructure, Qt, pandas, pyarrow, openpyxl, xlrd, ijson, lxml, or do I/O from `domain/`.
- **Never** introduce nondeterminism into engine output (unsorted set/dict iteration, time, RNG without fixed seed, locale-dependent formatting).
- **Never** block the UI thread; never touch Qt widgets from a worker thread.
- **Never** load a whole large file into memory when a streaming/chunked path exists.
- **Never** mutate the user's original source file. Output goes through the export engine to a chosen destination.
- **Never** perform a non-atomic write over an existing file (autosave, session, config, export).
- **Never** swallow exceptions (`except: pass`, bare `except`, catching and ignoring). Catch typed exceptions at the service boundary, log full detail, surface a clear message.
- **Never** hardcode secrets, license private keys, absolute machine paths, or environment-specific values. Use the `ConfigStore` and OS-appropriate user-data dirs.
- **Never** wire concrete types outside the composition root (`main.py`).
- **Never** add a DI framework; use manual constructor injection.
- **Never** weaken the import-lint config, mypy strictness, or lint rules to make a violation pass.
- **Never** emit raw stack traces to end users.
- **Never** ship a rule without its paired fixer behavior defined, a `rule_id`, tests, and a golden fixture.
- **Never** add telemetry, analytics, or any phone-home.

---

## 7. Extending the System (Plugins, Not Forks)

**Default to extension, not core modification.** New rules, fixers, parsers, exporters, and schemas should be added through the registration/plugin seams rather than by editing core engine code.

- **Built-ins** self-register via the `@register` decorator into the `RuleRegistry` at import time.
- **Third-party plugins** are discovered via `importlib.metadata.entry_points` in the groups: `importdoctor.rules`, `importdoctor.fixers`, `importdoctor.parsers`, `importdoctor.exporters`, `importdoctor.schemas`.
- Plugins depend on the versioned **Plugin SDK** (stable public interfaces + base classes + `plugin.toml` manifest: id, name, version, api_version, entry points, permissions).
- Respect the plugin lifecycle: discover → validate manifest → check `api_version` compatibility → load → init → register → run → shutdown. **Failures are isolated** — one bad plugin must never crash the app.
- Respect the sandbox/permissions model: filesystem/network access is *declared* in the manifest; **the core blocks network by default** to preserve the offline guarantee. Do not grant a plugin network access to satisfy a feature that belongs offline.

If a task genuinely requires changing a core port signature or the engine's execution model, treat it as an architecture change: update the relevant ADR/spec first, then implement.

See [04-plugins/01-plugin-architecture.md](04-plugins/01-plugin-architecture.md), [04-plugins/02-plugin-sdk.md](04-plugins/02-plugin-sdk.md), and [04-plugins/03-plugin-lifecycle-and-security.md](04-plugins/03-plugin-lifecycle-and-security.md).

---

## 8. Definition of Done

A change is **Done** only when **all** of the following hold:

- [ ] The relevant spec doc(s) were read; behavior matches the spec (or the spec was updated first).
- [ ] Canonical names used exactly.
- [ ] Dependency rule respected; `domain/` has no heavy imports; wiring only in `main.py`.
- [ ] No business logic in widgets; heavy work on `QThread` workers; UI thread never blocked.
- [ ] Any new rule has a paired fixer (`rule_id`), every mutation is a reversible `FixCommand`, source file untouched, writes are atomic.
- [ ] Offline/no-AI/deterministic/bounded-memory/no-telemetry invariants preserved.
- [ ] `mypy --strict`, `ruff`, `black`, and **import-lint** all pass.
- [ ] Unit tests added/updated; golden fixtures added/updated; reversibility + determinism tested; service tests use fake ports; UI smoke tests where applicable.
- [ ] Full type hints and docstrings on new public surface.
- [ ] Typed exceptions; no swallowed errors; user-facing messages are plain language; no raw stack traces to users.
- [ ] Docs updated in the same change set when behavior/config/interfaces changed.
- [ ] Conventional commit message; no secrets/hardcoded paths committed.
- [ ] Performance: no regression against benchmarks; streaming preserved for large inputs.

---

## 9. Per-PR Review Checklist

Use this when reviewing (or self-reviewing) a change before merge:

1. **Spec alignment** — Does the change match the cited spec doc? Was the spec updated if behavior changed?
2. **Layering** — Any inward-rule violation? Any heavy import in `domain/`? Any wiring outside `main.py`? (Confirm import-lint passes.)
3. **UI/threading** — Logic in widgets? Heavy work off the main thread? Workers communicating only via signals? Cancellation honored between chunks?
4. **Mutations** — Every change a reversible `FixCommand`? Staging + Apply/Discard respected? Source file untouched? Atomic writes? Bulk ops gated by preview + affected-count confirmation?
5. **Rules/fixers** — Paired by `rule_id`? Self-registered? Plain-language messages? Deterministic, sorted output?
6. **Invariants** — Offline, no-AI-in-core, deterministic, bounded-memory, no-telemetry all intact?
7. **Quality gates** — `mypy --strict`, `ruff`, `black`, import-lint green? Full type hints and docstrings?
8. **Tests** — Unit tests + golden fixtures present? Reversibility + determinism covered? Fake ports in service tests? UI smoke tests?
9. **Errors** — Typed exceptions, caught at service boundary, plain-language surface, full detail logged, nothing swallowed?
10. **Extensibility** — Could this have been a plugin/registration instead of a core edit? If core was changed, was it justified and spec/ADR updated?
11. **Hygiene** — No secrets, no hardcoded paths, conventional commit, focused scope, docs in sync.

---

## 10. Task → Spec Pointer Table

Read the listed doc(s) **first** for the corresponding task.

| If you are working on… | Read first |
|---|---|
| Overall layering / where code goes | [02-architecture/01-architecture-overview.md](02-architecture/01-architecture-overview.md), [09-adr/ADR-002-hexagonal-architecture.md](09-adr/ADR-002-hexagonal-architecture.md), [06-development/01-folder-structure.md](06-development/01-folder-structure.md) |
| Domain types (`Dataset`, `Issue`, `Fix`, `Severity`, ports) | [02-architecture/02-domain-model.md](02-architecture/02-domain-model.md), [06-development/03-data-models-and-interfaces.md](06-development/03-data-models-and-interfaces.md) |
| Application services | [02-architecture/03-application-services.md](02-architecture/03-application-services.md) |
| Wiring / composition root / DI | [02-architecture/04-dependency-injection.md](02-architecture/04-dependency-injection.md) |
| Threads, workers, `TaskManager`, cancellation | [02-architecture/05-concurrency-and-threading.md](02-architecture/05-concurrency-and-threading.md), [09-adr/ADR-005-threading-model.md](09-adr/ADR-005-threading-model.md) |
| Large files / streaming / memory | [02-architecture/06-large-file-streaming.md](02-architecture/06-large-file-streaming.md), [07-quality/02-performance-and-benchmarks.md](07-quality/02-performance-and-benchmarks.md) |
| Errors & logging | [02-architecture/07-error-handling-and-logging.md](02-architecture/07-error-handling-and-logging.md) |
| Crash recovery / autosave / journaling | [02-architecture/08-crash-recovery.md](02-architecture/08-crash-recovery.md) |
| Sessions | [02-architecture/09-session-management.md](02-architecture/09-session-management.md) |
| Configuration / `ConfigStore` / `QSettings` | [02-architecture/10-configuration.md](02-architecture/10-configuration.md) |
| Security & privacy / offline guarantee | [02-architecture/11-security-and-privacy.md](02-architecture/11-security-and-privacy.md) |
| Rule engine / execution planning | [03-engine/01-rule-engine.md](03-engine/01-rule-engine.md) |
| Writing a new rule | [03-engine/02-validation-rules-catalog.md](03-engine/02-validation-rules-catalog.md), [03-engine/01-rule-engine.md](03-engine/01-rule-engine.md) |
| Duplicate detection | [03-engine/03-duplicate-detection.md](03-engine/03-duplicate-detection.md) |
| Schema validation | [03-engine/04-schema-validation.md](03-engine/04-schema-validation.md) |
| Health score | [03-engine/05-health-score.md](03-engine/05-health-score.md) |
| Fixers / fix engine / staging / preview | [03-engine/06-fix-engine.md](03-engine/06-fix-engine.md) |
| Undo/redo / command stacks | [03-engine/07-undo-redo.md](03-engine/07-undo-redo.md) |
| Diff engine / changeset | [03-engine/08-diff-engine.md](03-engine/08-diff-engine.md) |
| Parsers (CSV/XLSX/XLS/JSON/XML) | [03-engine/09-parsers.md](03-engine/09-parsers.md), [09-adr/ADR-004-parsing-libraries.md](09-adr/ADR-004-parsing-libraries.md), [01-requirements/03-supported-formats.md](01-requirements/03-supported-formats.md) |
| Export engine / export profiles | [03-engine/10-export-engine.md](03-engine/10-export-engine.md) |
| Plugins (rules/fixers/parsers/exporters/schemas) | [04-plugins/01-plugin-architecture.md](04-plugins/01-plugin-architecture.md), [04-plugins/02-plugin-sdk.md](04-plugins/02-plugin-sdk.md), [04-plugins/03-plugin-lifecycle-and-security.md](04-plugins/03-plugin-lifecycle-and-security.md), [09-adr/ADR-003-plugin-entrypoints.md](09-adr/ADR-003-plugin-entrypoints.md) |
| UI architecture / models / views | [05-ui-ux/01-ui-architecture.md](05-ui-ux/01-ui-architecture.md) |
| Theming / dark mode / design tokens | [05-ui-ux/02-design-system-and-theming.md](05-ui-ux/02-design-system-and-theming.md) |
| Screens / layouts | [05-ui-ux/03-screens-and-layouts.md](05-ui-ux/03-screens-and-layouts.md) |
| Keyboard shortcuts / command palette | [05-ui-ux/04-keyboard-shortcuts.md](05-ui-ux/04-keyboard-shortcuts.md) |
| Accessibility | [05-ui-ux/05-accessibility.md](05-ui-ux/05-accessibility.md) |
| Diff viewer UI | [05-ui-ux/06-diff-viewer-ui.md](05-ui-ux/06-diff-viewer-ui.md) |
| Coding standards / style | [06-development/02-coding-standards.md](06-development/02-coding-standards.md) |
| Testing | [07-quality/01-testing-strategy.md](07-quality/01-testing-strategy.md) |
| CI/CD | [07-quality/03-ci-cd.md](07-quality/03-ci-cd.md) |
| Packaging / installers | [08-delivery/01-packaging-and-distribution.md](08-delivery/01-packaging-and-distribution.md) |
| Auto-update (the one network call) | [08-delivery/02-auto-update.md](08-delivery/02-auto-update.md) |
| Licensing | [08-delivery/03-licensing.md](08-delivery/03-licensing.md) |
| "Why is it this way?" decisions | [09-adr/](09-adr/) (all ADRs) |

---

*These rules are binding. When in doubt, read the spec; if the spec is silent or wrong, fix the spec before the code.*
