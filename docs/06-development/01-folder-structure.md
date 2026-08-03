# Folder Structure

**Document:** 06-development/01-folder-structure.md
**Status:** Draft v1.0
**Last updated:** 2026-06-28
**Related:** [../02-architecture/01-architecture-overview.md](../02-architecture/01-architecture-overview.md), [../02-architecture/04-dependency-injection.md](../02-architecture/04-dependency-injection.md), [02-coding-standards.md](02-coding-standards.md), [../04-plugins/02-plugin-sdk.md](../04-plugins/02-plugin-sdk.md), [../07-quality/03-ci-cd.md](../07-quality/03-ci-cd.md)

## Purpose

This document defines the canonical repository and source-tree layout for Import Doctor as a commercial, multi-package codebase. It maps every directory to its responsibility and to a hexagonal layer, makes the inward-only dependency rule visible at the filesystem level, and locates the tooling/configuration files that govern the build. It is the reference any contributor uses to know "where does this code go?"

## Table of Contents

1. [Layout principles](#1-layout-principles)
2. [Top-level repository tree](#2-top-level-repository-tree)
3. [The `importdoctor` application package](#3-the-importdoctor-application-package)
4. [`domain/` — the pure core](#4-domain--the-pure-core)
5. [`application/` — services & orchestration](#5-application--services--orchestration)
6. [`infrastructure/` — adapters](#6-infrastructure--adapters)
7. [`ui/` — PySide6 presentation](#7-ui--pyside6-presentation)
8. [`resources/` — non-code assets](#8-resources--non-code-assets)
9. [`main.py` — composition root](#9-mainpy--composition-root)
10. [The Plugin SDK package](#10-the-plugin-sdk-package)
11. [The `tests/` tree](#11-the-tests-tree)
12. [Tooling & configuration files](#12-tooling--configuration-files)
13. [Dependency-rule boundaries summarized](#13-dependency-rule-boundaries-summarized)
14. [Naming & placement rules](#14-naming--placement-rules)
15. [Open questions / future](#15-open-questions--future)

---

## 1. Layout principles

1. **The package mirrors the architecture.** The four hexagonal layers (`domain`, `application`, `infrastructure`, `ui`) are top-level Python subpackages so the dependency rule is visible and lintable by directory. See [../02-architecture/01-architecture-overview.md](../02-architecture/01-architecture-overview.md).
2. **Dependencies point inward only.** `ui → application → domain`; `infrastructure → domain` (implements ports). `domain` imports nothing heavy. Enforced by `import-linter` (see [02-coding-standards.md](02-coding-standards.md) and [../07-quality/01-testing-strategy.md](../07-quality/01-testing-strategy.md)).
3. **`src/` layout.** Production code lives under `src/` so tests run against the *installed* package, never the working directory — preventing accidental implicit-namespace imports and matching the shipped artifact.
4. **Monorepo, multiple distributions.** Two installable packages live in one repo: the application (`importdoctor`) and the stable, independently versioned Plugin SDK (`importdoctor_sdk`). They are wired by a workspace and share tooling.
5. **One concept per file; one responsibility per directory.** A rule, its paired fixer, and tests are discoverable from the `rule_id`.
6. **No business logic outside `domain`/`application`.** `ui` and `infrastructure` are thin shells.

---

## 2. Top-level repository tree

```text
import-doctor/
├── pyproject.toml              # Build system, deps, tool config (ruff/black/pytest/coverage)
├── mypy.ini                    # mypy --strict configuration (per-module overrides)
├── .importlinter              # Layer/boundary contracts (domain purity)
├── ruff.toml                   # Lint + format rules (or [tool.ruff] in pyproject)
├── uv.lock                     # Pinned, hashed dependency lock (reproducible builds)
├── README.md
├── LICENSE                     # Commercial EULA reference (see 08-delivery/03-licensing.md)
├── CHANGELOG.md                # Keep a Changelog format; drives release notes
├── CONTRIBUTING.md             # Branch/commit conventions, review checklist
├── SECURITY.md                 # Vulnerability disclosure policy
├── .gitignore
├── .gitattributes              # Enforce LF, mark golden fixtures as binary-safe
├── .pre-commit-config.yaml     # ruff, black, mypy, import-linter, end-of-file hooks
│
├── src/
│   ├── importdoctor/           # The application package  (see §3)
│   └── importdoctor_sdk/       # The public Plugin SDK package  (see §10)
│
├── tests/                      # Test suite, mirrors layers  (see §11)
│
├── packaging/                  # Build/installer specs  (see 08-delivery/01-packaging…)
│   ├── pyinstaller/
│   │   ├── importdoctor.spec   # One-folder + one-file build spec
│   │   ├── hooks/              # PyInstaller runtime/analysis hooks (lxml, pyarrow, openpyxl)
│   │   └── runtime_hooks/
│   ├── windows/
│   │   ├── installer.iss       # Inno Setup script (+ NSIS variant)
│   │   └── sign.ps1            # Authenticode signing (signtool)
│   ├── macos/
│   │   ├── entitlements.plist  # Hardened-runtime entitlements
│   │   ├── notarize.sh         # codesign + notarytool + stapler
│   │   └── dmg/                # DMG layout, background, license
│   └── linux/
│       └── AppImageBuilder.yml # AppImage recipe
│
├── benchmarks/                 # Performance harness  (see 07-quality/02-performance…)
│   ├── conftest.py
│   ├── datasets/               # Generators + manifests for 10k…1M-row corpora
│   ├── bench_parse.py
│   ├── bench_validate.py
│   ├── bench_fix.py
│   ├── bench_export.py
│   └── baselines/              # Committed throughput/memory baselines for CI gating
│
├── docs/                       # This specification suite
│
├── scripts/                    # Dev automation (not shipped)
│   ├── gen_fixtures.py
│   ├── make_release.py
│   └── update_manifest.py      # Build the signed auto-update JSON manifest
│
└── .github/
    └── workflows/
        ├── ci.yml              # lint → type → unit → integration → ui → golden
        ├── perf.yml            # Nightly + tagged performance gate
        └── release.yml         # Build matrix, sign, notarize, publish artifacts
```

---

## 3. The `importdoctor` application package

```text
src/importdoctor/
├── __init__.py                 # Version constant (__version__), public re-exports kept minimal
├── __main__.py                 # `python -m importdoctor` → calls main.run()
├── main.py                     # COMPOSITION ROOT (see §9) — only module aware of all concretes
├── constants.py                # App id, org name, data-dir names, entry-point group names
│
├── domain/                     # PURE CORE — no Qt, no pandas, no I/O   (see §4)
├── application/                # Services / orchestration                (see §5)
├── infrastructure/             # Adapters implementing domain ports      (see §6)
├── ui/                         # PySide6 presentation                    (see §7)
└── resources/                  # Icons, QSS themes, schemas, fixtures    (see §8)
```

**Layer dependency directions (allowed):**

| From \ May import | domain | application | infrastructure | ui | main.py |
|---|---|---|---|---|---|
| **domain** | ✓ | ✗ | ✗ | ✗ | ✗ |
| **application** | ✓ | ✓ | ✗ | ✗ | ✗ |
| **infrastructure** | ✓ | ✗ | ✓ | ✗ | ✗ |
| **ui** | ✓ | ✓ | ✗ | ✓ | ✗ |
| **main.py** | ✓ | ✓ | ✓ | ✓ | ✓ |

`application` depends on `domain` *ports*, never on `infrastructure` concretes — those are injected by `main.py`.

---

## 4. `domain/` — the pure core

The innermost layer. Pure Python only: stdlib + `typing`. **No** Qt, pandas, pyarrow, lxml, openpyxl, file/network I/O. Deterministic and unit-testable in isolation.

```text
domain/
├── __init__.py
├── models/
│   ├── __init__.py
│   ├── dataset.py              # Dataset (Protocol): columns, n_rows(), get/set, iter_column, chunks
│   ├── column.py               # Column, ColumnType, dtype taxonomy
│   ├── issue.py                # Issue, Location, Severity (ERROR/WARNING/INFO)
│   ├── fix.py                  # Fix, FixCommand (apply/revert, old_value/new_value, label)
│   ├── rule_result.py          # RuleResult, RulePlan
│   ├── schema.py               # Schema, ColumnConstraint (regex/range/enum/unique/format)
│   ├── health.py               # HealthScore, QualityDimension, dimension weights
│   ├── session.py              # Session, ParseOptions, FixJournalEntry, view/filter state
│   └── duplicates.py           # DuplicateGroup, MatchConfidence
├── ports.py                    # ALL Protocols: Parser, Rule, Fixer, Exporter,
│                               #   SchemaValidator, RuleRegistry, ConfigStore,
│                               #   SessionStore, Logger
├── rules/                      # Rule LOGIC only (pure); engine in application
│   ├── __init__.py
│   └── base.py                 # Rule/Fixer abstract bases, RuleMetadata, @register helper
├── errors.py                   # Domain exceptions: ParseError, UnsupportedFormatError,
│                               #   ValidationError, PluginError, SchemaError, FixError
├── types.py                    # Shared aliases: CellValue, RowIndex, ColumnId, ChunkSize
└── scoring.py                  # Pure health-score computation (weights → 0–100)
```

**Boundary rule:** anything in `domain` that needs the outside world expresses it as a **port** (Protocol) in `ports.py`. Concrete implementations live in `infrastructure`. See [../02-architecture/02-domain-model.md](../02-architecture/02-domain-model.md) and [../06-development/03-data-models-and-interfaces.md](03-data-models-and-interfaces.md).

---

## 5. `application/` — services & orchestration

Use-case orchestration. Depends on `domain` (models + ports) only. Knows *what* to do and in *what order*; delegates *how* to injected adapters. No Qt imports (workers that *wrap* services live in `ui/workers`).

```text
application/
├── __init__.py
├── services/
│   ├── __init__.py
│   ├── import_service.py       # Open file → choose Parser → stream into Dataset
│   ├── validation_service.py   # Plan + run rules, stream Issue batches
│   ├── fix_service.py          # Auto/bulk fix, staging, owns undo/redo stacks
│   ├── schema_service.py       # Validate/infer/load/save Schema
│   ├── health_service.py       # Compute HealthScore + per-dimension breakdown
│   ├── duplicate_service.py    # Exact + fuzzy detection, grouping
│   ├── diff_service.py         # Structured changeset (before/after) for diff viewer
│   ├── export_service.py       # Stream Dataset → Exporter; change-log export
│   └── session_service.py      # Build/restore Session; recent sessions
├── engine/
│   ├── __init__.py
│   ├── rule_engine.py          # Execution planner: per-chunk vs full-pass; runs Rules
│   ├── execution_plan.py       # RulePlan construction, scheduling
│   └── pipeline.py             # Parse→validate→fix→export pipeline coordination
├── commands/
│   ├── __init__.py
│   ├── command_stack.py        # Undo/redo stacks, transactions (bulk = one transaction)
│   └── transaction.py          # Grouped FixCommand transaction
├── tasks/
│   ├── __init__.py
│   ├── task_manager.py         # Owns long-running work, cancellation tokens (Qt-free)
│   └── cancellation.py         # CancellationToken (cooperative, checked between chunks)
└── dto.py                      # Service-boundary data-transfer objects (UI-facing, Qt-free)
```

**Note:** `TaskManager` here is the framework-agnostic coordinator. The Qt `QThread`/`Worker` glue lives in `ui/workers` (see §7 and [../02-architecture/05-concurrency-and-threading.md](../02-architecture/05-concurrency-and-threading.md)).

---

## 6. `infrastructure/` — adapters

Concrete implementations of `domain` ports. This is the **only** place heavy third-party format/IO libraries are imported. Depends inward on `domain`; never on `application` or `ui`.

```text
infrastructure/
├── __init__.py
├── parsers/                    # implement domain.ports.Parser  (see 03-engine/09-parsers)
│   ├── __init__.py
│   ├── csv_parser.py           # pandas + pyarrow backend; charset-normalizer; dialect sniff
│   ├── excel_xlsx_parser.py    # openpyxl read-only streaming
│   ├── excel_xls_parser.py     # xlrd (legacy)
│   ├── json_parser.py          # ijson streaming; JSON Lines
│   ├── xml_parser.py           # lxml.etree.iterparse streaming
│   └── detection.py            # Format/encoding/delimiter detection
├── rules/                      # Built-in Rule implementations, self-register via @register
│   ├── __init__.py
│   ├── completeness.py         # missing/empty/required
│   ├── validity.py             # type/format/regex/range/enum
│   ├── consistency.py          # casing, whitespace, units, date normalization
│   ├── uniqueness.py           # duplicate/unique-key rules
│   ├── structure.py            # row width, headers, encoding artifacts
│   └── catalog.py              # registry import side-effects aggregator
├── fixers/                     # Fixer implementations paired by rule_id
│   ├── __init__.py
│   ├── whitespace_fixer.py
│   ├── case_fixer.py
│   ├── date_fixer.py
│   ├── number_fixer.py
│   ├── encoding_fixer.py
│   └── fill_fixer.py
├── exporters/                  # implement domain.ports.Exporter (streaming)
│   ├── __init__.py
│   ├── csv_exporter.py
│   ├── xlsx_exporter.py        # openpyxl write-only streaming
│   ├── json_exporter.py
│   ├── xml_exporter.py
│   └── changelog_exporter.py   # applied-fix summary export
├── schemas/                    # SchemaValidator + schema (de)serialization
│   ├── __init__.py
│   ├── validator.py
│   ├── serializer.py           # Schema <-> JSON
│   └── inference.py            # Draft schema from sample
├── datasets/                   # Concrete Dataset backing store
│   ├── __init__.py
│   ├── arrow_dataset.py        # Arrow-backed columnar in-memory Dataset
│   └── spill.py                # Memory-map / spill-to-disk for very large files
├── registry/
│   ├── __init__.py
│   ├── rule_registry.py        # RuleRegistry concrete; @register decorator target
│   └── plugin_loader.py        # entry_points discovery, manifest validation, isolation
├── persistence/
│   ├── __init__.py
│   ├── session_store.py        # SessionStore: serialize/restore Session
│   ├── autosave.py             # Write-ahead journaling, atomic temp+rename
│   └── config_store.py         # ConfigStore over QSettings (typed accessors)
├── logging/
│   ├── __init__.py
│   └── file_logger.py          # Logger: rotating file handler, structured context, no telemetry
├── update/
│   ├── __init__.py
│   └── update_checker.py       # Signed JSON manifest check (only optional network call)
└── licensing/
    ├── __init__.py
    └── license_validator.py    # Local asymmetric-signature license validation
```

> `config_store.py` and `session_store` import `QSettings`/`QtCore` for storage primitives only — this is permitted because they sit in `infrastructure`, not `domain`. The import-lint contract forbids Qt only inside `domain` and `application`.

---

## 7. `ui/` — PySide6 presentation

The outermost layer. Imports `application` (services, DTOs) and `domain` models for typing. Owns all Qt. Never imports `infrastructure` directly — concrete adapters arrive via injected services.

```text
ui/
├── __init__.py
├── app.py                      # QApplication setup, palette/theme bootstrap, i18n
├── main_window.py              # QMainWindow: menus, toolbars, docks, status bar
├── command_palette.py          # Ctrl+Shift+P command palette
├── shortcuts.py                # Remappable shortcut registry (persisted via ConfigStore)
├── widgets/
│   ├── __init__.py
│   ├── data_grid.py            # Virtualized table view (row-window virtualization)
│   ├── issue_panel.py          # Streaming issue list, grouped by rule/severity
│   ├── health_panel.py         # Health score gauge + per-dimension breakdown
│   ├── diff_viewer.py          # Side-by-side before/after grid, synced scroll
│   ├── schema_editor.py        # Define/import/edit Schema
│   ├── action_history.py       # Undo/redo stack panel, jump-to-state
│   ├── duplicate_panel.py      # Duplicate groups + representative-row selection
│   ├── export_dialog.py        # Export options + profiles
│   ├── preview_dialog.py       # Pre-commit fix preview (diff + affected count)
│   └── plugins_dialog.py       # Enable/disable plugins, permissions display
├── models/                     # QAbstractItemModel adapters over domain Dataset/Issue
│   ├── __init__.py
│   ├── dataset_model.py        # QAbstractTableModel over Dataset (lazy, windowed)
│   ├── issue_model.py          # Issue list/tree model
│   ├── diff_model.py           # Changeset model for diff viewer
│   └── schema_model.py
├── workers/                    # Qt threading glue (QThread + Worker(QObject))
│   ├── __init__.py
│   ├── worker.py               # Base Worker(QObject): progress/issuesBatch/finished/failed
│   ├── parse_worker.py
│   ├── validate_worker.py
│   ├── fix_worker.py
│   ├── export_worker.py
│   └── qt_task_manager.py      # Bridges application.TaskManager to QThread lifecycle
├── themes/
│   ├── __init__.py
│   ├── theme_manager.py        # Light/Dark/system-follow, runtime switch, persisted
│   └── tokens.py               # Color/spacing/typography tokens (severity colors, CB-safe)
├── dialogs/
│   ├── __init__.py
│   ├── error_dialog.py         # Plain-language, actionable error surface
│   └── recovery_dialog.py      # Crash-recovery "restore session?" prompt
└── i18n/
    └── __init__.py             # Translation loading (Qt .qm) hooks
```

See [../05-ui-ux/01-ui-architecture.md](../05-ui-ux/01-ui-architecture.md), [../05-ui-ux/02-design-system-and-theming.md](../05-ui-ux/02-design-system-and-theming.md), and [../05-ui-ux/06-diff-viewer-ui.md](../05-ui-ux/06-diff-viewer-ui.md).

---

## 8. `resources/` — non-code assets

```text
resources/
├── __init__.py                 # importlib.resources access helpers
├── icons/                      # SVG/PNG icon set (light + dark variants)
├── themes/
│   ├── light.qss
│   ├── dark.qss
│   └── base.qss                # Shared rules referencing tokens
├── schemas/                    # Bundled starter schemas (JSON)
├── fonts/                      # Bundled UI fonts (license-cleared)
├── i18n/                       # Compiled .qm translation files
└── samples/                    # Small in-app sample datasets
```

Assets are accessed via `importlib.resources` so they resolve correctly inside PyInstaller bundles (see [../08-delivery/01-packaging-and-distribution.md](../08-delivery/01-packaging-and-distribution.md)).

---

## 9. `main.py` — composition root

The single module that imports from **all** layers. It:

1. Reads configuration (`ConfigStore`).
2. Instantiates the `RuleRegistry`, imports built-in rules/fixers/parsers/exporters (triggering `@register`), then discovers plugins via `importlib.metadata.entry_points`.
3. Constructs concrete adapters (parsers, exporters, stores, logger, dataset factory).
4. Constructs application services with constructor injection (no DI framework).
5. Builds the `QApplication` and `MainWindow`, wires services and the Qt `TaskManager`.
6. Runs the Qt event loop; handles crash-recovery prompt on startup.

```python
# main.py (signature-level sketch — not full implementation)
def build_container(config: ConfigStore) -> Container: ...
def run(argv: list[str]) -> int: ...
```

See [../02-architecture/04-dependency-injection.md](../02-architecture/04-dependency-injection.md).

---

## 10. The Plugin SDK package

Independently versioned, minimal-dependency public surface that third-party plugin authors depend on. It **re-exports stable contracts** from `domain` (or re-declares stub-compatible Protocols) plus base classes, the manifest model, and a compatibility/version helper. It must never pull in Qt or heavy parsing libs.

```text
src/importdoctor_sdk/
├── __init__.py                 # __api_version__, public exports
├── interfaces.py               # Stable Protocols: Parser, Rule, Fixer, Exporter, SchemaValidator
├── base.py                     # BaseRule, BaseFixer, BaseParser, BaseExporter (convenience)
├── models.py                   # Re-exported value types: Issue, Fix, Severity, Schema, Dataset
├── registration.py             # @register decorator + entry-point group name constants
├── manifest.py                 # plugin.toml schema: id, name, version, api_version,
│                               #   entry_points, permissions (filesystem/network)
├── permissions.py              # Permission model + offline-by-default enforcement helpers
├── testing.py                  # Fakes/harness so plugin authors can unit-test against ports
├── version.py                  # api_version compatibility check (semver range)
└── py.typed                    # PEP 561 marker — ships type info to plugin authors
```

Entry-point groups (LOCKED): `importdoctor.rules`, `importdoctor.fixers`, `importdoctor.parsers`, `importdoctor.exporters`, `importdoctor.schemas`. See [../04-plugins/01-plugin-architecture.md](../04-plugins/01-plugin-architecture.md), [../04-plugins/02-plugin-sdk.md](../04-plugins/02-plugin-sdk.md), [../04-plugins/03-plugin-lifecycle-and-security.md](../04-plugins/03-plugin-lifecycle-and-security.md), and [../09-adr/ADR-003-plugin-entrypoints.md](../09-adr/ADR-003-plugin-entrypoints.md).

---

## 11. The `tests/` tree

The test tree mirrors the layers, with dedicated areas for golden-file regression and property-based tests. See [../07-quality/01-testing-strategy.md](../07-quality/01-testing-strategy.md).

```text
tests/
├── conftest.py                 # Shared fixtures, fakes, tmp data-dir, qtbot wiring
├── fakes/
│   ├── __init__.py
│   ├── fake_ports.py           # FakeParser/Exporter/ConfigStore/SessionStore/Logger
│   └── fake_dataset.py         # In-memory deterministic Dataset for domain tests
│
├── domain/                     # PURE unit tests — fast, no I/O, no Qt
│   ├── rules/                  # One test module per rule (test_<rule_id>.py)
│   ├── fixers/                 # One per fixer; assert reversibility (apply→revert)
│   ├── models/                 # Dataset/Issue/Fix/Schema/HealthScore invariants
│   └── test_scoring.py
│
├── application/                # Service tests with fake ports
│   ├── test_import_service.py
│   ├── test_validation_service.py
│   ├── test_fix_service.py     # staging, undo/redo, bulk transaction
│   ├── test_rule_engine.py     # per-chunk vs full-pass planning
│   ├── test_export_service.py
│   ├── test_duplicate_service.py
│   ├── test_diff_service.py
│   └── test_task_manager.py    # cancellation semantics
│
├── infrastructure/             # Adapter tests (real libs, small fixtures)
│   ├── parsers/                # CSV/XLSX/XLS/JSON/XML incl. encodings, dialects
│   ├── exporters/
│   ├── schemas/
│   ├── datasets/               # Arrow dataset, spill behavior
│   └── persistence/            # autosave atomicity, config round-trip
│
├── ui/                         # pytest-qt: smoke + interaction
│   ├── test_main_window.py
│   ├── test_data_grid.py       # virtualization, large-model navigation
│   ├── test_issue_panel.py     # streaming batches render incrementally
│   ├── test_diff_viewer.py
│   └── test_workers.py         # signal contracts, cancellation from UI
│
├── golden/                     # Golden-file regression (dirty → expected clean)
│   ├── csv/{input,expected,profiles}/
│   ├── xlsx/{input,expected,profiles}/
│   ├── json/{input,expected,profiles}/
│   ├── xml/{input,expected,profiles}/
│   └── test_golden.py          # Parametrized over all (format, case) pairs
│
├── property/                   # Hypothesis property-based tests
│   ├── test_parser_roundtrip.py
│   └── test_rule_invariants.py
│
├── plugins/                    # Plugin discovery/lifecycle/isolation/permissions
│   ├── sample_plugin/          # Installable fixture plugin
│   └── test_plugin_loader.py
│
└── architecture/
    └── test_import_lint.py     # Asserts import-linter contracts (domain purity)
```

---

## 12. Tooling & configuration files

| File | Purpose |
|---|---|
| `pyproject.toml` | PEP 621 metadata; two distributions; deps; `[tool.ruff]`, `[tool.black]`, `[tool.pytest.ini_options]`, `[tool.coverage]`; entry-point group declarations for built-ins |
| `mypy.ini` | `--strict` baseline; per-module overrides for third-party libs lacking stubs (`openpyxl`, `xlrd`, `ijson`) |
| `.importlinter` | Layer contracts: `domain` forbidden imports (Qt, pandas, pyarrow, lxml, openpyxl, xlrd, ijson, I/O); independence/forbidden contracts between layers |
| `ruff.toml` (or inline) | Lint rule selection (E,F,I,UP,B,S,ANN,…), line length 100, formatter config |
| `uv.lock` | Fully pinned + hashed dependency graph for reproducible CI and packaging |
| `.pre-commit-config.yaml` | ruff (lint+format), mypy, import-linter, trailing-whitespace/eol hooks |
| `.github/workflows/ci.yml` | Lint → type → import-lint → unit → integration → UI → golden |
| `.github/workflows/perf.yml` | Performance benchmark gate (see [../07-quality/02-performance-and-benchmarks.md](../07-quality/02-performance-and-benchmarks.md)) |
| `.github/workflows/release.yml` | Build matrix per OS, sign/notarize, publish (see [../07-quality/03-ci-cd.md](03-ci-cd.md)) |
| `packaging/pyinstaller/importdoctor.spec` | One-folder & one-file build definitions + data/asset inclusion |
| `benchmarks/baselines/` | Committed perf baselines that CI compares against to gate regressions |

Example `pyproject.toml` skeleton (illustrative):

```toml
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
name = "importdoctor"
requires-python = ">=3.12"
dependencies = [
  "PySide6", "pandas", "pyarrow", "openpyxl", "xlrd",
  "ijson", "lxml", "charset-normalizer",
]

[project.entry-points."importdoctor.rules"]      # built-ins self-register too
core = "importdoctor.infrastructure.rules.catalog"

[tool.ruff]
line-length = 100
target-version = "py312"
[tool.ruff.lint]
select = ["E", "F", "I", "UP", "B", "S", "ANN", "RUF"]

[tool.pytest.ini_options]
addopts = "--strict-markers --strict-config -ra"
testpaths = ["tests"]
```

---

## 13. Dependency-rule boundaries summarized

```mermaid
flowchart LR
    UI[ui/ (PySide6)] --> APP[application/ (services)]
    APP --> DOM[domain/ (pure core, ports)]
    INFRA[infrastructure/ (adapters)] --> DOM
    MAIN[main.py composition root] -.wires.-> UI
    MAIN -.wires.-> APP
    MAIN -.wires.-> INFRA
    INFRA -. implements .-> DOM
```

- **Forbidden:** `domain` importing anything from `application`, `infrastructure`, `ui`, or heavy libs.
- **Forbidden:** `application` importing `infrastructure`, `ui`, or Qt.
- **Forbidden:** `infrastructure` importing `application` or `ui`.
- **Allowed:** everything importing `domain` models/ports; `main.py` importing all.
- Each rule above is a contract in `.importlinter`, verified by `tests/architecture/test_import_lint.py`.

---

## 14. Naming & placement rules

- A new rule goes in `infrastructure/rules/<dimension>.py`; its fixer in `infrastructure/fixers/<name>_fixer.py`; they share a `rule_id`. Tests in `tests/domain/rules/` (pure logic) and a golden case under `tests/golden/<format>/`.
- A new parser/exporter goes in `infrastructure/parsers|exporters/` and implements the matching port. No format library may be imported outside these directories.
- New Qt widgets go in `ui/widgets/`; their model adapters in `ui/models/`; threading in `ui/workers/`.
- DTOs crossing the service→UI boundary live in `application/dto.py` and stay Qt-free.
- Public, plugin-facing contracts change only in `importdoctor_sdk`, with an `__api_version__` bump.

---

## 15. Implementation status (incremental build)

The repository is being implemented one module at a time, bottom-up per the dependency
rule. Current state:

| Area | Status | Notes |
|------|--------|-------|
| `domain/` (models, ports, errors, types) | **Implemented** | Includes the hybrid `Parser` contract (`sniff→SniffResult`, `parse→ParseResult`), enriched `ParseOptions` (CSV fields), and `Dataset` cell access by **name or index** (`ColumnRef`). All gates green. |
| `infrastructure/dataset/` (Arrow `Dataset` + builder + factory) | **Implemented** | `ArrowDataset` over `pyarrow.Table` with a sparse staging overlay; 100% covered. |
| `infrastructure/parsers/` (CSV/TSV) | **Implemented** | `CsvParser` (pyarrow primary path) + encoding/delimiter/header detection. |
| Parser pandas fallback; Arrow spill/mmap | **Deferred** | Per-row recovery (`on_bad_row` SKIP/RECORD_ISSUE) needs the pandas fallback; spill-to-disk needs the streaming budget work. Interfaces unchanged when added. |
| `domain/rules/base.py` (Rule/Fixer + `@register`) | **Implemented** | Richer metadata-based `Rule` (`RuleMetadata`, `RuleScope`, `RuleContext`, `WorkUnit`) and propose-based `Fixer` (`Fix`, `FixKind`) per the engine docs; built-in self-registration collector. |
| `infrastructure/registry/` (`InMemoryRuleRegistry`) | **Implemented** | Implements the (enriched) `RuleRegistry` port; `build_default_registry()` wires built-ins. |
| `infrastructure/rules/` + `infrastructure/fixers/` | **Implemented** | First built-ins: `whitespace.trim`, `completeness.required-field`, `validity.non-printable` (+ paired fixers for the first and third). |
| `application/engine/` (planner + `RuleEngine`) | **Implemented** | Deterministic chunked run loop; streams `Issue` batches; produces `RuleResult`s. CELL/ROW rules execute; COLUMN/finalize deferred (no built-ins use them). |
| `application/services/` (`ImportService`, `ValidationService`) + `application/tasks/` | **Implemented** | End-to-end parse→validate works; import-linter enforces application has no infra/Qt. |
| `domain/commands.py` + `application/commands/` (`CommandStack`) | **Implemented** | `EditCommand`/`Transaction` (reversible) + linear undo/redo stack with jump-to-state and dirty marker. |
| `application/services/fix_service.py` | **Implemented** | Propose→preview→apply (one reversible command) + undo/redo; staging via the dataset overlay (separate `StagingDataset` collapsed, documented). |
| Health module (M6) — `domain/models/health.py` + `application/services/health_service.py` | **Implemented** | Richer doc-05 model (Outcome/Band/RuleScore/DimensionScore/HealthScore/DimensionWeights/HealthSnapshot); `RuleResult` gained dimension/evaluated_rows/rule_weight; deterministic aggregation (computed_at injected); doc-05 §4 worked example is a golden test. No `domain/scoring.py` (aggregation in the service). |
| Duplicate engine (M7) — `infrastructure/duplicates/` + `application/services/duplicate_service.py` + `DuplicateDetector` port | **Implemented** | Exact tier: normalization + composite-key BLAKE2b hashing, streaming, deterministic groups/representatives; merge candidates + per-row issues. Richer `DuplicateGroup` (reconciliation #8). Fuzzy tier is a documented future extension point. |
| Export engine (M8) — `infrastructure/exporters/` + `application/services/export_service.py` + `ChangeLogWriter` port | **Implemented** | CSV/TSV, XLSX (openpyxl write-only), JSON (records/lines/nested), XML (lxml incremental); atomic temp+fsync+rename; streaming; progress; cancellation; formula-injection-safe; change-log sidecar (CSV/JSON/MD). Richer `ExportOptions`/`Exporter` (reconciliation #9). |
| Parsers refactor + XLSX/JSON/XML (M9–M11) — `infrastructure/parsers/base.py` (`StreamingParser`) + `xlsx_parser`/`json_parser`/`xml_parser` | **Implemented** | CSV refactored to the shared `StreamingParser` reference base; all parsers share one lifecycle (sniff→read→chunk→progress→cancel→stats→`ParseResult`) and produce equivalent `Dataset`/`ParseResult`; `ImportService` needs no parser-specific logic. XLSX (openpyxl read-only), JSON (ijson; array/lines/nested/record_path), XML (lxml iterparse, XXE-hardened). All 4 registered. |
| Schema Validation (M12) — richer `Schema` model + `domain/rules/constraints.py` + `application/services/schema_service.py` | **Implemented** | Richer doc-04 `Schema`/`ColumnSchema`/`Constraints`/`HeaderMapping`/`InferenceOptions` + JSON (de)serialization; per-column constraint rules (regex/range/length/enum/type/required) compiled + run through the engine; structural + in-service uniqueness checks; deterministic header auto-mapping + draft-schema inference. Reconciliations #10/#11. |
| Session Manager (M13) — `infrastructure/persistence/session_store.py` + `application/services/session_service.py` + `Session.to_dict/from_dict` | **Implemented** | JSON `.iddoc` (atomic temp+fsync+rename), autosave/recovery snapshot, recent-sources index, source SHA-256 integrity; restore re-parses + replays the fix journal deterministically. |
| Crash Recovery (M14) — `infrastructure/persistence/{journal,app_lock}.py` + `application/services/recovery_service.py` + `domain/models/recovery.py` | **Implemented** | Write-ahead NDJSON journal (append+fsync, per-line checksum, torn-line drop, compaction), `AppLock` (fcntl advisory lock + stale-reclaim crash signal), `RecoveryService` (poll/record/checkpoint/restore/discard). New ports `RecoveryJournal`/`ProcessLock`. |
| Benchmark Framework (M15) — `benchmarks/` | **Implemented** | Dependency-light stdlib harness (median/p95 time + tracemalloc peak), deterministic seeded generators (CSV/JSON/XML), parse/validate/export benchmarks, JSON report + regression gate. Spec `07-quality/04-benchmark-framework.md`. Reconciliation #12. |
| Plugin SDK (M16) — `src/importdoctor/sdk/` | **Implemented** | Curated Qt-free façade: `SDK_VERSION`/`API_VERSION` + SemVer compat, `plugin.toml` manifest model, permissions (defaults-deny), `param()` helper, base classes, `testing` kit, `py.typed`. Realized as `importdoctor.sdk` subpackage (reconciliation #14). |
| Plugin Loader (M17) — `infrastructure/registry/plugin_loader.py` | **Implemented** | Entry-point discovery (5 locked groups), manifest validation, `api_version` compat gate, offline-permission gate, guarded registration with per-component failure isolation (built-in wins collisions), injectable discovery seams. |
| Configuration (M18) — `infrastructure/persistence/config_store.py` + `application/config/` | **Implemented** | Qt-free JSON `FileConfigStore` (atomic, corrupt-quarantine, typed reads), `Settings` facade, central `DEFAULTS` catalog, versioned `migrate`. `QSettings` adapter deferred to UI (reconciliation #13). |
| Logging (M19) — `infrastructure/logging/file_logger.py` | **Implemented** | `RotatingFileLogger` (stdlib logging, 5 MiB×5 rotation), context JSON tail, correlation-id binding, path redaction, local crash reports (retain 20). No network handlers (test-enforced). |
| Theme System (M20) — `ui/themes/{tokens,qss}.py` + `resources/themes/base.qss` | **Implemented** | Qt-free design tokens (light/dark/high-contrast, colorblind-safe severity palette + icon shapes), theme resolution (system-follow), `{group.key}` QSS renderer. Qt `ThemeManager(QObject)` deferred to the UI shell (reconciliation #14). |
| Desktop UI (M21–M33) — `ui/{workers,themes,app,models,presenters,views,dialogs}/` | **Implemented** | PySide6 shell: Worker/`TaskManager` threading bridge, Qt `ThemeManager`, main window + navigable screens (dashboard, validation, issue explorer, duplicate/rule managers, diff), import/export/preferences dialogs, Qt models + filter proxy, presenters, shortcut system, command palette, task center, notifications. Held to pytest-qt smoke tests, omitted from the ≥98% gate. Reconciliation #15 (incl. the pyarrow×QThread env caveat). |
| Hardening & delivery (M34–M39) — `application/performance/`, `application/reporting/`, `ui/a11y.py`, `infrastructure/{crypto,update,licensing}/`, `packaging/` | **Implemented** | Performance tuner, Markdown doc/report generator, accessibility helpers, Ed25519 signed auto-update (verify-before-trust, offline-safe), offline license validation (trial/tiers, tamper→Free) + `LicenseService`, and PyInstaller/per-OS installer tooling (signing gated on release secrets). Reconciliation #16. |
| `main.py` composition root (M40) | **Implemented** | `build_services()` (testable, headless) wires config/logger/registry(+plugins)/services/recovery/licensing; thin Qt `run()` launches the app. `main.py`/`__main__.py` omitted from the coverage gate; e2e open→validate→export test in `tests/test_main.py`. |
| `.importlinter` contracts | **6 active** | `domain-purity`, `application-isolation`, `infrastructure-isolation`, `sdk-isolation`, `ui-isolation`, and the full `layers` (ui→application→domain) — all green. |

**Standing decision (2026-06-28):** where the detailed engine docs conflict with the lean
interfaces catalog (`06-development/03-data-models-and-interfaces.md`), the **engine docs win**;
the catalog is reconciled to match and implementation proceeds. Adopted so far: richer
`HealthScore` (doc 05), hybrid `Parser`/`ParseResult` + name/index `Dataset` access, and the
metadata-based `Rule` + propose-based `Fixer` (docs 01/06).

**Resolved spec decision (2026-06-28):** the `HealthScore` conflict is settled in favor of
the richer model in `03-engine/05-health-score.md` (canonical). Aggregation will live in
`application/health_service.py` (not `domain/scoring.py`), and `RuleResult` gains
`dimension`/`evaluated_rows`/`rule_weight`. The interim lean domain types ship today and will
be migrated to the richer shape when the **Health module** is implemented; doc-02 §13 will be
updated to match at that time. No current module depends on these types.

## 16. Open questions / future

- **Workspace tooling:** finalize whether `uv` workspace or `hatch` envs manage the two-package monorepo (lean: `uv`).
- **i18n catalog ownership:** whether translation sources live in-repo or in a separate localization repo.
- **Optional AI plugin package:** if ever built, it ships as a separate distribution depending only on `importdoctor_sdk` (per [../09-adr/ADR-001-no-ai-in-core.md](../09-adr/ADR-001-no-ai-in-core.md)); it must not appear in this tree's core paths.
- **Generated stubs directory:** whether to vendor `.pyi` stubs for un-typed deps under `stubs/`.
