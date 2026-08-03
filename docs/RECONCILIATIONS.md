# Reconciliations Log

A running record of decisions made where the implementation reconciled a conflict or gap in
the spec suite. Standing policy: where a detailed engine/feature doc conflicts with the lean
interfaces catalog (`docs/06-development/03-data-models-and-interfaces.md`), the **engine doc
wins**; the catalog is reconciled to match.

| # | Date | Decision | Rationale | Status |
|---|------|----------|-----------|--------|
| 1 | 2026-06-28 | Richer `HealthScore`/`RuleResult` model (doc-05) is canonical | Engine doc is the detailed, intended design | **Done (M6)** |
| 2 | 2026-06-28 | Hybrid `Parser` contract: `sniff()->SniffResult`, `parse()->ParseResult`, sink-based | Engine doc (09-parsers) richer than catalog | Done (M2) |
| 3 | 2026-06-28 | `Dataset` cell access by name **or** index (`ColumnRef`) | Reconcile catalog (name) vs streaming/parser docs (index) | Done (M2) |
| 4 | 2026-06-28 | Metadata-based `Rule` + propose-based `Fixer` (`Fix`/`FixKind`) | Engine docs (01-rule-engine, 06-fix-engine) richer than catalog | Done (M3) |
| 5 | 2026-06-28 | Coverage gate: ≥98% on domain+application+infrastructure; `importdoctor.ui` excluded (~60% via pytest-qt) | Testing-strategy doc sets tiered targets; UI to 98% is brittle/impractical | Active policy |
| 6 | 2026-06-28 | Delivery (Installer/Auto-Update/Licensing): full real logic tested with test keys/fixtures; production certs/keys/endpoint supplied at release | Secrets cannot be real before release; logic must not be stubbed | Active policy |
| 7 | 2026-06-28 | Thin-spec modules (Benchmark, Command Palette, Notifications, Background Task Manager, Performance Optimizer, Doc Generator) get a short spec doc + this log entry before implementation | Avoid inventing architecture silently | Active policy |
| 8 | 2026-06-28 | Richer `DuplicateGroup` model (doc-03): `group_id`, `kind`, `key_columns`, `representative`, `members: tuple[DuplicateMember]`, `confidence`, `rule_id` (+ `NormalizationOptions`, `RepresentativeStrategy`); new `DuplicateDetector` port | Engine doc (03) richer than lean catalog `DuplicateGroup` | **Done (M7)** |
| 9 | 2026-06-28 | Richer `ExportOptions`/`Exporter` (doc-10): full per-format options + enums (`Quoting`/`FormulaSafety`/`JsonShape`/`ChangeLogFormat`/`XmlFieldMapping`); `Exporter` gains `extensions`/`default_extension`/`supports` and returns `ExportResult`; new `ChangeLogWriter` port. Kept path-based + token/on_progress for consistency with the `Parser` port (vs the doc's `DestinationRef`/keyword-only). | Engine doc (10) richer than lean catalog `ExportOptions`/`Exporter` | **Done (M8)** |
| 10 | 2026-06-28 | Richer `Schema` model (doc-04): `ColumnSchema`/`Constraints`/`HeaderMapping`/`InferenceOptions`, extended `ColumnType` (DECIMAL/EMAIL/PHONE/URL/ENUM/TIME); JSON (de)serialization with `format_version`. Replaces lean `ColumnRule`/`Constraint`/`ConstraintKind`. | Engine doc (04) richer than lean catalog `Schema` | **Done (M12)** |
| 11 | 2026-06-28 | `SchemaValidator` realized as the **application** `SchemaService` (the rule engine it compiles into lives in the application layer, so an infra adapter can't use it); constraint rules live in `domain/rules/constraints.py`; cross-row uniqueness checked in-service (engine finalize phase deferred). The doc's `compile→ExecutionPlan`/`IssueSink` port signature is adapted to a boundary-respecting `validate→Iterator[Issue]` / `map_headers` / `infer`. `Rule` Protocol's `rule_id`/`metadata` made read-only (property/ClassVar compatible). | doc-04 port shape would violate the hexagonal dependency rule | **Done (M12)** |
| 12 | 2026-08-03 | **Benchmark framework (M15)** built on a dependency-light stdlib harness (`time`/`tracemalloc`) rather than requiring `pytest-benchmark`/`psutil`; deterministic seeded generators; regression-gate logic implemented + unit-tested; `bench_ui`/`psutil` sampler/perf CI workflow deferred. Short spec written (`07-quality/04-benchmark-framework.md`). | Thin-spec module (decision 7); keeps the harness runnable/testable anywhere; UI/CI wiring belongs to later phases | **Done (M15)** |
| 13 | 2026-08-03 | **ConfigStore (M18)** realized as a Qt-free JSON `FileConfigStore` (atomic writes) implementing the real port, plus an application `Settings` facade + central `DEFAULTS` + versioned `migrate`. The doc specifies a `QSettings` backing store; a `QSettings` adapter for the same port lands with the UI. | QtCore is a UI dependency; the headless engine (recent lists, health weights) reads config and must not pull in Qt; the port is Qt-agnostic | **Done (M18)** |
| 15 | 2026-08-03 | **Phase 4 UI (M21-M33)** on PySide6 (offscreen in CI). Foundation: Worker(QObject)/`TaskManager` bridge (queued-connection `run` dispatch + main-thread teardown to avoid a QThread self-wait hang), Qt `ThemeManager`, app shell, Qt models (issue/dataset/diff) + filter proxy, presenters, dialogs, and screens (dashboard/validation/issue-explorer/duplicate/rule-manager/diff/export/preferences), shortcut system, and thin-spec Command Palette (M31)/Task Center (M32)/Notifications (M33) with short specs (`05-ui-ux/07,08,09`). UI held to pytest-qt smoke/interaction tests and **omitted from the ≥98% core gate** (decision #5). **Known env note:** running the Arrow-backed parse/validate engine on a Qt worker thread deadlocks under headless WSL/offscreen (pyarrow thread-pool × QThread); presenters are therefore tested with fake services (the real services are covered synchronously), and real on-thread parsing is to be validated on target desktop platforms in delivery hardening (candidate: `use_threads=False` on the streaming CSV reader). | Standing policy; keep UI tests deterministic and the core engine Qt-free; the threading bridge is correct (pure-Python work on it is stable) | **Done (M21-M33)** |
| 14 | 2026-08-03 | **Plugin SDK (M16)** realized as the `importdoctor.sdk` subpackage (matches the doc's `importdoctor.sdk` import path + own `SDK_VERSION`/`API_VERSION`); a standalone `importdoctor-sdk` distribution wrapper is a packaging step deferred to delivery. **Plugin loader (M17)** lives in `infrastructure/registry` (uses the SDK + `importlib.metadata`), with injectable discovery seams for testing. **Theme system (M20)** ships the Qt-free token model + QSS renderer now; the Qt `ThemeManager(QObject)` and live `QApplication` styling land with the UI shell. New import-linter contracts: `sdk-isolation`, `ui-isolation`. | Standing policy (engine/feature doc wins); keeps SDK/theme foundations testable without Qt; boundaries enforced in CI | **Done (M16/M17/M20)** |

## Detail notes

### #1 — HealthScore / RuleResult richer model (Module 6)
- `domain/models/health.py`: added `Outcome`, `Band` enums; `RuleScore`, `DimensionScore`,
  `DimensionWeights`, `HealthSnapshot`; `HealthScore` now carries `band`, `dimensions:
  tuple[DimensionScore, ...]`, `total_rows`, `total_issues`, `computed_at`, `config_hash`.
- `domain/models/rule_result.py`: `RuleResult` gained `dimension`, `evaluated_rows`,
  `rule_weight`.
- **Reconciliation of the N/A case:** doc-05 §5 types `HealthScore.overall` as `float`, but
  §11 requires an empty dataset / no-rules-run to show **N/A** (not 0). Implemented as
  `overall: float | None` and `band: Band | None` (None ⇒ N/A), consistent with
  `DimensionScore.value: float | None`. doc-02 §13 updated to the richer shape.
- **Determinism:** `computed_at` is injected into `HealthService.compute(...)` (not read from
  the wall clock in pure code) so results are reproducible and testable (ADR-001).
- Aggregation lives in `application/services/health_service.py` (per doc-05 §6); no
  `domain/scoring.py` was created.
