# Import Doctor

> Offline Desktop Data Quality Platform

![Python](https://img.shields.io/badge/python-3.12%2B-blue)
![Types: mypy](https://img.shields.io/badge/types-mypy--strict-blue)
![Lint: ruff](https://img.shields.io/badge/lint-ruff-7c3aed)
![Architecture: import-linter](https://img.shields.io/badge/architecture-enforced-success)
![Tests](https://img.shields.io/badge/tests-342%20passing-brightgreen)
![Coverage](https://img.shields.io/badge/coverage-98%25-brightgreen)
![License](https://img.shields.io/badge/license-TBA-lightgrey)
![Status](https://img.shields.io/badge/status-pre--release-orange)

**Import Doctor** validates and repairs messy spreadsheet and data files — CSV, Excel, JSON,
and XML — entirely on your machine. It detects data-quality issues in plain language, fixes
them safely and reversibly, and exports a clean file. No data ever leaves the local machine,
and the validation engine is fully deterministic (no AI in the core).

> **Project status:** the engine and all four import/export formats are implemented and
> tested. The desktop UI and packaging are planned but **not yet built** — there is currently
> no graphical application to launch (see [Current Project Status](#current-project-status)).

---

## Why Import Doctor?

Business users constantly move data between systems via spreadsheets — and those imports fail
constantly. A single bad character, a wrong date format, or a duplicate key can break an
entire load, often with a cryptic "import failed" and no explanation.

| Scenario | Typical failure |
|----------|-----------------|
| **ERP / SAP migrations** | Rigid templates reject a whole file over one malformed value |
| **HR / payroll imports** | Missing required fields, encoding corruption in names |
| **CRM / candidate imports** | Duplicate emails, inconsistent phone/date formats |
| **Financial data cleaning** | Numbers stored as text, currency symbols, stripped leading zeros |
| **Broken CSV / Excel files** | Wrong delimiter, hidden characters, mismatched columns |

Import Doctor's job is to **show exactly what's wrong, fix it safely, and export clean data** —
offline, deterministically, and without modifying the original file.

---

## Key Features

### ✅ Implemented

| Feature | Notes |
|---------|-------|
| **Multi-format import** | CSV/TSV, Excel (XLSX), JSON/JSONL, XML — streamed, never fully buffered |
| **Multi-format export** | CSV/TSV, XLSX, JSON, XML, with atomic writes and a change-log sidecar |
| **Deterministic rule engine** | Chunked, streaming, reproducible issue detection |
| **Schema validation** | Declarative schemas (types, required, regex/range/enum/length/unique), header auto-mapping, draft-schema inference |
| **Fix engine** | Reversible fixes with full undo/redo and a staging layer; the source file is never mutated |
| **Health score** | 0–100 quality score with per-dimension breakdown |
| **Exact duplicate detection** | Composite-key hashing with configurable keys and merge candidates |
| **Formula-injection-safe export** | Neutralizes `= + - @` payloads when writing spreadsheets |
| **XXE-hardened XML** | External entities, DTDs, and network access disabled |

### 🚧 Partial / Designed

| Feature | State |
|---------|-------|
| **Fuzzy duplicate matching** | Exact tier shipped; fuzzy (blocking + similarity) is designed with clean extension points, not yet built |
| **Large-file spill-to-disk** | In-memory streaming is implemented; Arrow spill/memory-map for files beyond RAM is deferred |

### 🔮 Planned

| Feature | Phase |
|---------|-------|
| Desktop UI (PySide6) — dashboard, issue explorer, diff viewer | UI |
| Plugin SDK + loader (rules, fixers, parsers, exporters, schemas) | Cross-cutting |
| Session management & crash recovery | Persistence |
| Configuration & structured logging | Cross-cutting |
| Theming (light / dark / high-contrast) | UI |
| Benchmark framework | Quality |
| Installers, auto-update, licensing | Delivery |

---

## Supported Formats

| Format | Import | Export | Status |
|--------|:------:|:------:|--------|
| CSV / TSV | ✅ | ✅ | Stable |
| Excel (XLSX) | ✅ | ✅ | Stable (read-only streaming in; write-only stream out) |
| JSON / JSONL | ✅ | ✅ | Stable (array / lines / nested) |
| XML | ✅ | ✅ | Stable (XXE-hardened) |
| Excel (XLS, legacy) | ✅ | ✅ | Stable (xlrd; sheet selection, cell types, error cells) |

Every parser produces an identical `Dataset` and `ParseResult`, so the rest of the engine is
format-agnostic.

---

## Architecture

Import Doctor follows a **Hexagonal (Ports & Adapters)** architecture. The pure domain core
knows nothing about Qt, pandas, or files; everything else depends inward.

```mermaid
graph TD
    UI[UI · PySide6 · planned] --> APP[Application · services + engine]
    APP --> DOM[Domain · pure core, ports, models]
    INFRA[Infrastructure · adapters] --> DOM
    APP -. uses ports .-> DOM
    MAIN[main.py · composition root · planned] -.wires.-> UI
    MAIN -.wires.-> APP
    MAIN -.wires.-> INFRA
```

| Layer | Responsibility |
|-------|----------------|
| **Domain** | Pure value objects, enums, and `Protocol` ports. Imports only the standard library — no Qt, pandas, or I/O. |
| **Application** | Use-case services (import, validation, fix, health, duplicate, export, schema) and the rule engine. Qt-free; depends only on domain ports. |
| **Infrastructure** | Adapters that implement the ports: Arrow dataset, format parsers/exporters, registry. The only layer allowed to use heavy libraries. |
| **UI** *(planned)* | Thin PySide6 presentation over the application services; contains no business logic. |

The boundary rules are **mechanically enforced** by [Import Linter](https://import-linter.readthedocs.io/)
in the test suite (domain purity; application has no infrastructure/Qt; infrastructure has no
application).

---

## Current Project Status

| Area | Status |
|------|:------:|
| Domain core | ✅ |
| Dataset (Arrow-backed) | ✅ |
| Parsers (CSV / XLSX / JSON / XML) | ✅ |
| Validation & rule engine | ✅ |
| Schema validation | ✅ |
| Fix engine (undo / redo) | ✅ |
| Health score | ✅ |
| Duplicate detection (exact) | ✅ |
| Export engine | ✅ |
| Session & crash recovery | 🔮 |
| Plugin SDK & loader | 🔮 |
| Configuration & logging | 🔮 |
| Desktop UI | 🔮 |
| Installer / packaging | 🔮 |

**~90 source files · 342 tests · 98% coverage** (non-UI). See [`docs/PROGRESS.md`](docs/PROGRESS.md)
for a detailed session-by-session log.

---

## Repository Structure

```text
import-doctor/
├── src/importdoctor/
│   ├── domain/              # Pure core: models, ports, errors, types, rules, commands
│   │   ├── models/          #   Dataset, Issue, Fix, Schema, HealthScore, Session, …
│   │   ├── rules/           #   Rule/Fixer contracts + constraint rules
│   │   ├── ports.py         #   All capability interfaces (Protocols)
│   │   └── commands.py      #   Reversible EditCommand / Transaction
│   ├── application/         # Use-case services + rule engine (Qt-free)
│   │   ├── engine/          #   Execution planner + RuleEngine
│   │   ├── services/        #   import / validation / fix / health / duplicate / export / schema
│   │   ├── commands/        #   Undo/redo command stack
│   │   └── tasks/           #   Cancellation tokens
│   ├── infrastructure/      # Adapters (heavy libraries live here)
│   │   ├── dataset/         #   Arrow-backed Dataset + builder
│   │   ├── parsers/         #   CSV / XLSX / JSON / XML + shared StreamingParser base
│   │   ├── exporters/       #   CSV / XLSX / JSON / XML + change-log
│   │   ├── duplicates/      #   Exact-match engine (normalization + hashing)
│   │   └── registry/        #   In-memory rule/parser/exporter registry
│   └── constants.py
├── tests/                   # Mirrors the layers; + architecture import-lint test
├── docs/                    # Full specification suite (single source of truth)
│   ├── RECONCILIATIONS.md   #   Decisions where implementation reconciled the specs
│   └── …                    #   Architecture, engine, plugins, UI/UX, delivery, ADRs
├── pyproject.toml           # Dependencies + ruff / pytest / coverage config
├── mypy.ini                 # mypy --strict configuration
├── .importlinter            # Hexagonal boundary contracts
└── CLAUDE.md                # Development rules / contributor guardrails
```

---

## Tech Stack

| Area | Tools |
|------|-------|
| Language | Python 3.12+ |
| Data | PyArrow, openpyxl, lxml, ijson, charset-normalizer |
| Desktop (planned) | PySide6 (Qt 6) |
| Testing | pytest, pytest-cov |
| Quality | mypy (`--strict`), ruff (lint + format), Import Linter |

---

## Quality Standards

| Standard | Enforcement |
|----------|-------------|
| **Hexagonal architecture** | Import Linter contracts (domain purity, layer isolation) |
| **Strict typing** | `mypy --strict`, fully type-hinted |
| **Linting & formatting** | `ruff check` + `ruff format` |
| **High test coverage** | ≥ 98% on domain + application + infrastructure |
| **Deterministic engine** | No randomness, wall-clock, or host-locale in detection/fixes |
| **Streaming architecture** | Chunked parse / validate / fix / export; bounded memory |
| **Safety** | Source files never mutated; reversible fixes; atomic writes |

---

## Development Workflow

```text
Parser
  ↓
Dataset (Arrow-backed, streamed in chunks)
  ↓
Validation (rules + schema)
  ↓
Fixes (staged, reversible, undo/redo)
  ↓
Health (0–100 score)
  ↓
Export (atomic, formula-safe)
```

---

## Build & Test

> There is **no graphical application yet** — the desktop UI is planned. Today the project is
> an importable engine validated by its test suite. "Building" means setting up the
> environment and running the quality gates.

```bash
# 1. Create and activate a virtual environment
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate

# 2. Install the package (editable) + dev tools
pip install -e ".[dev]"
```

```bash
# Run the test suite with coverage
pytest --cov=importdoctor --cov-report=term-missing

# Lint and format check
ruff check src tests
ruff format --check src tests

# Static type checking (strict)
mypy src/importdoctor

# Architecture boundary checks
lint-imports
```

Packaging (PyInstaller installers for Windows / macOS / Linux) is **planned** and not yet
available.

---

## Roadmap

| Phase | Scope | Status |
|-------|-------|:------:|
| **Phase 1 — Engine foundations** | Domain core, Arrow dataset, CSV parser, rule engine, fix pipeline | ✅ Done |
| **Phase 2 — Engine completion** | Health score, duplicate detection, export engine | ✅ Done |
| **Phase 3 — Formats & schema** | XLSX / JSON / XML parsers, schema validation | ✅ Done |
| **Phase 4 — Persistence, plugins & cross-cutting** | Session, crash recovery, benchmarks, Plugin SDK + loader, configuration, logging, theming | 🔮 Planned |
| **Phase 5 — Desktop UI** | PySide6 dashboard, import wizard, issue explorer, diff viewer, export wizard | 🔮 Planned |
| **Phase 6 — Delivery & integration** | Composition root, installers, auto-update, licensing, end-to-end | 🔮 Planned |

---

## Screenshots

Screenshots are not captured in this repository yet; the desktop UI itself is implemented.

| View | Status |
|------|--------|
| Dashboard | 🔮 Coming soon |
| Validation screen | 🔮 Coming soon |
| Issue explorer | 🔮 Coming soon |
| Health report | 🔮 Coming soon |

---

## Performance Goals

These are **design targets** for the streaming architecture (not yet benchmarked):

| Target | Goal |
|--------|------|
| Mid-size files | ~100k rows parsed + validated smoothly |
| Large files | ~1M rows / ~500 MB without exhausting memory |
| Memory | Bounded by chunk size, not file size (streaming) |
| Responsiveness | First issues surfaced quickly; cancellable operations |

A dedicated benchmark framework (Phase 4) will measure and gate these.

---

## Contributing

Contributions are welcome once the project reaches its first public release. In the meantime:

1. Read `CLAUDE.md` (development rules) and the specs under `docs/`.
2. Keep the hexagonal boundaries intact — new external behavior goes behind a port with an
   adapter in `infrastructure/`.
3. Every change must pass: `ruff`, `ruff format`, `mypy --strict`, `lint-imports`, and
   `pytest` (coverage ≥ 98% on non-UI code).
4. New rules/fixers/parsers/exporters ship with unit tests.

---

## License

Import Doctor is **proprietary commercial software**.
Copyright (c) 2026 Vamsi Krishna Dasari. All rights reserved.

It is licensed, not sold. See [EULA.txt](EULA.txt) for the terms, [LICENSE.txt](LICENSE.txt)
for the copyright notice, and [PRIVACY.md](PRIVACY.md) for the privacy policy.

The application is built on third-party open-source components listed in
[THIRD-PARTY-NOTICES.txt](THIRD-PARTY-NOTICES.txt). Qt is used through PySide6 under the
**GNU LGPL v3.0**, whose text is vendored in `licenses/` and ships with the application. That
licence constrains how the product may be packaged — the build must stay a one-folder bundle so
the Qt libraries remain replaceable — and is the reason the EULA carves out reverse engineering
of those components.

Regenerate the component list after changing a dependency:

```bash
python tools/third_party_notices.py
```

> The legal documents were drafted by an engineer, not a lawyer, and have not been reviewed by
> one. They reflect the stated intent rather than legal advice, and should be reviewed by a
> qualified solicitor before commercial distribution.

## Acknowledgements

Built on excellent open-source projects:
[Python](https://www.python.org/) ·
[PySide6](https://doc.qt.io/qtforpython/) ·
[PyArrow](https://arrow.apache.org/) ·
[openpyxl](https://openpyxl.readthedocs.io/) ·
[lxml](https://lxml.de/) ·
[ijson](https://github.com/ICRAR/ijson) ·
[charset-normalizer](https://github.com/jawah/charset_normalizer) ·
[pytest](https://docs.pytest.org/) ·
[ruff](https://docs.astral.sh/ruff/) ·
[mypy](https://mypy-lang.org/) ·
[Import Linter](https://import-linter.readthedocs.io/)

---

## Support

**dasarivamsikrishna07@gmail.com**

Response time: best effort, typically within 1-2 business days.

When reporting a problem, include what you were doing, what you expected, what happened
instead, and the log file from `%LOCALAPPDATA%\ImportDoctor\logs`.
The log records what the program did, not what your data contains. Please do not send
your data file unless asked.

See [docs/USER-GUIDE.md](docs/USER-GUIDE.md) for the full user guide.
