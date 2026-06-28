# Import Doctor — Progress & Session Handoff

**Last updated:** 2026-06-28
**Purpose:** A single place to resume work in a new session. Pairs with
[`RECONCILIATIONS.md`](RECONCILIATIONS.md) (decision log) and
[`06-development/01-folder-structure.md`](06-development/01-folder-structure.md) (live status table).

---

## TL;DR

- **12 of 40 planned modules implemented.** Engine is feature-complete for
  import → validate → fix → dedupe → health → export across 4 formats.
- **Quality:** ~90 source files, **342 tests, 98% coverage** (non-UI). All gates green.
- **Next up:** Phase 4 (persistence, plugins, config/logging, theming) → Phase 5 (UI) →
  Phase 6 (delivery & integration).
- **GitHub:** private repo `dasarivamsikrishna07/import-doctor` (branch `main`).

---

## Environment

| Item | Value |
|------|-------|
| Working dir | `/mnt/c/Users/dasari/Documents/doctool` |
| Python | 3.12 |
| Virtualenv | `.venv/` (gitignored). Activate: `source .venv/bin/activate` |
| Installed | runtime deps + `mypy ruff import-linter pytest pytest-cov`, installed editable `pip install -e . --no-deps` (or `.[dev]`) |
| GitHub | `dasarivamsikrishna07/import-doctor` (private), authenticated via `gh` |
| Approved plan | `~/.claude/plans/import-doctor-remaining-synchronous-kettle.md` (modules 6–40) |

### Quality gates (run all before considering a module done)
```bash
source .venv/bin/activate
ruff check src tests
ruff format --check src tests
mypy src/importdoctor
lint-imports
pytest --cov=importdoctor --cov-report=term-missing   # core coverage must stay ≥ 98%
```

---

## What's implemented (modules 1–12)

| # | Module | Key locations |
|---|--------|---------------|
| 1 | Domain core | `domain/models/*`, `domain/ports.py`, `domain/errors.py`, `domain/types.py` |
| 2 | Arrow dataset + CSV parser | `infrastructure/dataset/arrow_dataset.py`, `infrastructure/parsers/csv_parser.py` |
| 3 | Rule engine foundation | `domain/rules/base.py`, `infrastructure/registry/`, `infrastructure/rules/`, `infrastructure/fixers/` |
| 4 | Validation pipeline | `application/engine/`, `application/services/{import,validation}_service.py` |
| 5 | Fix pipeline (undo/redo) | `domain/commands.py`, `application/commands/command_stack.py`, `application/services/fix_service.py` |
| 6 | Health module | `domain/models/health.py`, `application/services/health_service.py` |
| 7 | Duplicate detection (exact) | `infrastructure/duplicates/`, `application/services/duplicate_service.py` |
| 8 | Export engine | `infrastructure/exporters/`, `application/services/export_service.py` |
| 9–11 | XLSX / JSON / XML parsers | `infrastructure/parsers/{base,xlsx_parser,json_parser,xml_parser}.py` |
| 12 | Schema validation | `domain/models/schema.py`, `domain/rules/constraints.py`, `application/services/schema_service.py` |

### Shared parser lifecycle (Phase 2 requirement)
All parsers subclass `infrastructure/parsers/base.py::StreamingParser` and share one lifecycle
(sniff → read → chunk → progress → cancellation → stats → `ParseResult`). `ImportService` is
format-agnostic; every parser yields an equivalent `Dataset`/`ParseResult`.

---

## Key decisions (full log in `RECONCILIATIONS.md`)

Standing policy: where a detailed **engine/feature doc** conflicts with the lean **interfaces
catalog** (`docs/06-development/03-data-models-and-interfaces.md`), the **engine doc wins**;
the catalog is reconciled and implementation proceeds.

| # | Decision |
|---|----------|
| 1 | Richer `HealthScore`/`RuleResult` (Outcome/Band/RuleScore/DimensionScore + weights) |
| 2 | Hybrid `Parser`: `sniff→SniffResult`, `parse→ParseResult`, sink-based |
| 3 | `Dataset` cell access by name **or** index (`ColumnRef`) |
| 4 | Metadata-based `Rule` + propose-based `Fixer` |
| 5 | Coverage gate: ≥98% on domain+application+infrastructure; **UI excluded** (~60% smoke) |
| 6 | Delivery (installer/update/licensing): real logic + test keys; prod secrets at release |
| 7 | Thin-spec modules get a short spec doc + reconciliation entry before coding |
| 8 | Richer `DuplicateGroup` model + `DuplicateDetector` port |
| 9 | Richer `ExportOptions`/`Exporter` + `ChangeLogWriter` port |
| 10 | Richer `Schema` model (`ColumnSchema`/`Constraints`/`HeaderMapping`/`InferenceOptions`) |
| 11 | `SchemaValidator` realized as an application service (engine lives in application); constraint rules in `domain/rules/constraints.py`; cross-row uniqueness checked in-service |

### Deferred (designed, not built)
- Fuzzy duplicate matching (exact tier done; blocking + similarity = extension point).
- Arrow spill-to-disk / memory-map for files larger than RAM.
- pandas per-row CSV recovery fallback (`on_bad_row` SKIP/RECORD_ISSUE).
- Rule-engine finalize phase (COLUMN-aggregate / CROSS_ROW / DATASET execution); uniqueness
  is handled directly in the schema/duplicate services for now.

---

## Pacing

Execute sequentially; **pause at each phase boundary** and at any public-API change for a
quick checkpoint (per the approved plan, decision 3).

---

## Next: Phase 4 — Persistence, Plugins & Cross-cutting (Modules 13–20)

| # | Module | Governing doc | Notes |
|---|--------|---------------|-------|
| 13 | Session Manager | `02-architecture/09-session-management.md` | `SessionStore` port + `Session` model exist |
| 14 | Crash Recovery | `02-architecture/08-crash-recovery.md` | write-ahead NDJSON journal, atomic writes |
| 15 | Benchmark Framework | `07-quality/02-performance-and-benchmarks.md` | thin spec → write short spec first |
| 16 | Plugin SDK | `04-plugins/02-plugin-sdk.md` | new `src/importdoctor_sdk/` distribution |
| 17 | Plugin Loader | `04-plugins/01,03` | entry-points discovery, isolation, permissions |
| 18 | Configuration | `02-architecture/10-configuration.md` | `QSettingsConfigStore` (QtCore allowed in infra) |
| 19 | Logging | `02-architecture/07-error-handling-and-logging.md` | rotating file logger, no telemetry |
| 20 | Theme System | `05-ui-ux/02-design-system-and-theming.md` | begins the UI layer; add `ui` import-linter contracts |

**On entering Phase 4:** add the `ui` package import-linter contracts when `ui/` lands, and
the full `layers` contract in the final integration module (40).

---

## After Phase 4
- **Phase 5 — Desktop UI (M21–33):** dashboard, import wizard, validation screen, issue
  explorer, duplicate/rule managers, diff viewer, export wizard, preferences, shortcuts,
  command palette, background task manager, notifications. UI tested via pytest-qt (~60%),
  excluded from the 98% gate.
- **Phase 6 — Hardening & Delivery (M34–40):** performance optimizer, accessibility,
  installer, auto-update, licensing, documentation generator, and the `main.py` composition
  root + end-to-end smoke tests + packaging.

---

## How to resume

1. `cd /mnt/c/Users/dasari/Documents/doctool && source .venv/bin/activate`
2. Run the gate suite above to confirm a green baseline.
3. Open the approved plan (`~/.claude/plans/import-doctor-remaining-synchronous-kettle.md`) and
   start the next module (Phase 4 → Module 13).
4. Read the governing `/docs` file for that module before coding; reconcile against the
   interfaces catalog per the standing policy; record any reconciliation in `RECONCILIATIONS.md`.
5. Update the status table in `06-development/01-folder-structure.md` and this file as modules land.
