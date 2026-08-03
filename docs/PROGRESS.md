# Import Doctor — Progress & Session Handoff

**Last updated:** 2026-08-03
**Purpose:** A single place to resume work in a new session. Pairs with
[`RECONCILIATIONS.md`](RECONCILIATIONS.md) (decision log) and
[`06-development/01-folder-structure.md`](06-development/01-folder-structure.md) (live status table).

---

## TL;DR

- **33 of 40 planned modules implemented.** Engine feature-complete; persistence, plugins, config,
  logging, theming done; **the full PySide6 desktop UI (dashboard → validation → issue explorer →
  duplicate/rule managers → diff → export/preferences dialogs → shortcuts, command palette, task
  center, notifications) now landed** on the worker/TaskManager threading bridge.
- **Quality:** **635 tests, 99% core coverage** (UI excluded per policy, smoke-tested via
  pytest-qt offscreen). All gates green (ruff, ruff-format, mypy --strict, import-linter
  [5 contracts], pytest).
- **Next up:** Phase 5 — Hardening & Delivery (Modules 34–39) → Phase 6 — Final Integration
  (Module 40: `main.py` composition root wiring services→presenters→UI, full `layers` contract,
  end-to-end tests, packaging).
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

## Phase 3 — Persistence, Plugins & Cross-cutting (Modules 13–20) — ✅ DONE

| # | Module | Key locations |
|---|--------|---------------|
| 13 | Session Manager | `infrastructure/persistence/session_store.py`, `application/services/session_service.py`, `domain/models/session.py` (to_dict/from_dict) |
| 14 | Crash Recovery | `infrastructure/persistence/{journal,app_lock}.py`, `application/services/recovery_service.py`, `domain/models/recovery.py`, ports `RecoveryJournal`/`ProcessLock` |
| 15 | Benchmark Framework | `benchmarks/` (harness, generators, bench_*, run.py), spec `07-quality/04-benchmark-framework.md` |
| 16 | Plugin SDK | `src/importdoctor/sdk/` (version, manifest, permissions, params, base, testing, façade + `py.typed`) |
| 17 | Plugin Loader | `infrastructure/registry/plugin_loader.py` (discover/validate/compat/permission-gate/register, isolation) |
| 18 | Configuration | `infrastructure/persistence/config_store.py` (JSON `FileConfigStore`), `application/config/` (Settings/DEFAULTS/migrate) |
| 19 | Logging | `infrastructure/logging/file_logger.py` (rotating, context, redaction, crash reports; no network) |
| 20 | Theme System | `ui/themes/{tokens,qss}.py`, `resources/themes/base.qss` (Qt-free foundation; Qt `ThemeManager` deferred) |

Import-linter now enforces **5 contracts** (domain-purity, application-isolation,
infrastructure-isolation, sdk-isolation, ui-isolation). See `RECONCILIATIONS.md` #12–#14 for the
scoping decisions (Qt-free config/theme, native benchmark harness, SDK subpackage).

## Phase 4 — Desktop UI (Modules 21–33, PySide6) — ✅ DONE

| # | Module | Key locations |
|---|--------|---------------|
| — | UI foundation | `ui/workers/{worker,task_manager,service_workers}.py`, `ui/themes/theme_manager.py`, `ui/app/{application,main_window}.py` |
| 21 | Dashboard | `ui/views/{dashboard_view,health_panel}.py` |
| 22 | Import Wizard | `ui/dialogs/import_options_dialog.py`, `ui/presenters/import_presenter.py` |
| 23 | Validation Screen | `ui/views/validation_view.py`, `ui/presenters/validation_presenter.py` |
| 24 | Issue Explorer | `ui/models/{issue_list_model,issue_filter_proxy}.py`, `ui/views/{issue_explorer_view,bulk_action_bar}.py` |
| 25 | Duplicate Manager | `ui/views/duplicate_review_view.py` |
| 26 | Rule Manager | `ui/views/rule_manager_view.py` |
| 27 | Diff Viewer | `ui/models/{dataset_table_model,diff_table_model}.py`, `ui/views/diff_view.py` |
| 28 | Export Wizard | `ui/dialogs/export_dialog.py` |
| 29 | Preferences | `ui/dialogs/preferences_dialog.py` |
| 30 | Keyboard Shortcuts | `ui/app/shortcuts.py` |
| 31 | Command Palette | `ui/app/command_router.py`, `ui/views/command_palette.py`, spec `05-ui-ux/07` |
| 32 | Background Task Center | `ui/views/task_center.py`, spec `05-ui-ux/08` |
| 33 | Notifications | `ui/views/notifications.py`, spec `05-ui-ux/09` |

Threading bridge notes and the pyarrow×QThread env caveat are in `RECONCILIATIONS.md` #15. UI is
smoke-tested with pytest-qt (offscreen) and omitted from the ≥98% core gate.

## Next: Phase 5 — Hardening & Delivery (Modules 34–39)

Performance optimizer (34), accessibility (35), installer (36), auto-update (37), licensing (38),
documentation generator (39). Then Phase 6 — Final Integration (Module 40): `main.py` composition
root wiring services→presenters→UI (and validating real on-thread parsing on desktop platforms),
the full `layers` import-linter contract, end-to-end tests, and packaging.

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
