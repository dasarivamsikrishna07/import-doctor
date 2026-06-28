# Testing Strategy

**Document:** 07-quality/01-testing-strategy.md
**Status:** Draft v1.0
**Last updated:** 2026-06-28
**Related:** [../06-development/01-folder-structure.md](../06-development/01-folder-structure.md), [../06-development/02-coding-standards.md](../06-development/02-coding-standards.md), [02-performance-and-benchmarks.md](02-performance-and-benchmarks.md), [03-ci-cd.md](03-ci-cd.md), [../03-engine/01-rule-engine.md](../03-engine/01-rule-engine.md), [../04-plugins/03-plugin-lifecycle-and-security.md](../04-plugins/03-plugin-lifecycle-and-security.md), [../09-adr/ADR-001-no-ai-in-core.md](../09-adr/ADR-001-no-ai-in-core.md)

## Purpose

This document defines how Import Doctor is tested so that a deterministic, offline data-quality engine can be shipped commercially with confidence. It specifies the test pyramid (pure-domain units up through UI smoke), the golden-file regression model that locks "dirty input → clean output" per format, property-based and determinism testing, performance and plugin tests, the import-lint boundary test, coverage targets, and the fixture/test-data strategy. The hexagonal architecture is what makes most of this fast: the pure `domain` and fake-port `application` tests need no Qt, files, or network.

## Table of Contents

1. [Goals & principles](#1-goals--principles)
2. [The test pyramid](#2-the-test-pyramid)
3. [Domain unit tests](#3-domain-unit-tests)
4. [Application service tests (fake ports)](#4-application-service-tests-fake-ports)
5. [Infrastructure / adapter tests](#5-infrastructure--adapter-tests)
6. [UI tests with pytest-qt](#6-ui-tests-with-pytest-qt)
7. [Golden-file regression](#7-golden-file-regression)
8. [Property-based testing](#8-property-based-testing)
9. [Determinism testing](#9-determinism-testing)
10. [Large-file / streaming tests](#10-large-file--streaming-tests)
11. [Plugin tests](#11-plugin-tests)
12. [Import-lint boundary test](#12-import-lint-boundary-test)
13. [Performance tests](#13-performance-tests)
14. [Coverage targets](#14-coverage-targets)
15. [Test data & fixtures](#15-test-data--fixtures)
16. [Markers, selection & CI mapping](#16-markers-selection--ci-mapping)
17. [Open questions / future](#17-open-questions--future)

---

## 1. Goals & principles

- **Determinism is the product.** Per [ADR-001](../09-adr/ADR-001-no-ai-in-core.md), same input ⇒ same issues/fixes. The suite asserts this directly (§9).
- **Fast feedback.** The bulk of tests are pure-domain and run in milliseconds, with no Qt/IO. Slower tiers (UI, golden, perf) are isolated by markers.
- **Test behavior at the right layer.** Logic is tested in `domain`; orchestration in `application` with fakes; format I/O in `infrastructure`; rendering in `ui`.
- **No real files leave the machine; no network in tests.** Network is mocked/forbidden, matching the offline guarantee.
- **Reversibility & non-destruction are invariants**, asserted for every fixer (source files never mutated; `apply`→`revert` restores exactly).
- **Regressions are locked by golden files** so refactors can't silently change cleaning output.

---

## 2. The test pyramid

```text
            ┌───────────────────────────┐
            │   UI smoke / interaction  │   pytest-qt   (few, slower)
            ├───────────────────────────┤
            │  Golden-file regression   │   per format  (medium)
            ├───────────────────────────┤
            │  Integration / adapters   │   real libs, small fixtures
            ├───────────────────────────┤
            │ Application services       │   fake ports  (many, fast)
            ├───────────────────────────┤
            │   Domain unit tests        │   pure Python (most, fastest)
            └───────────────────────────┘
   Cross-cutting: property-based · determinism · performance · plugin · import-lint
```

Approximate distribution target: ~60% domain, ~20% application, ~10% infrastructure, ~5% golden, ~5% UI; property/determinism/perf/plugin layered across. Tree layout in [../06-development/01-folder-structure.md §11](../06-development/01-folder-structure.md).

---

## 3. Domain unit tests

Location: `tests/domain/`. Pure, no I/O, no Qt. The largest and fastest tier.

- **Per-rule tests** (`tests/domain/rules/test_<rule_id>.py`): for each `Rule`, assert it emits the right `Issue`s (correct `rule_id`, `severity`, `location`, plain-language `message`, `suggested_fix`) on crafted `Dataset`s, and emits nothing on clean input. Cover rule scope: cell, column, row, cross-row (duplicates), dataset-level.
- **Per-fixer tests** (`tests/domain/fixers/`): assert the fix produces the expected `new_value`, and crucially that **`revert()` restores `old_value` exactly** (reversibility invariant). Assert the source/original is never mutated (only staging).
- **Model invariants** (`tests/domain/models/`): `Dataset` Protocol contract via `FakeDataset`; `Issue`/`Fix` frozen/hashable; `Schema` constraint evaluation; `HealthScore` weighting math (`scoring.py`) — Passed=1/Warning=0.5/Failed=0, weighted by affected-row ratio and dimension weights, clamped 0–100.
- Tests use the in-memory `FakeDataset` fixture so no parser is involved.

```python
def test_date_format_rule_flags_ambiguous(make_dataset):
    ds = make_dataset(columns=["dob"], rows=[["13/01/2020"], ["2020-01-13"]])
    issues = DateFormatRule().check(ds)
    assert {i.rule_id for i in issues} == {"core.validity.date-format"}
    assert issues[0].severity is Severity.WARNING
```

---

## 4. Application service tests (fake ports)

Location: `tests/application/`. Services are tested against **fake adapters** implementing the `domain` ports (`tests/fakes/fake_ports.py`) — no real files, no Qt.

- `ImportService`: chooses the right `Parser` for a format; streams into a `Dataset`; surfaces `UnsupportedFormatError`.
- `ValidationService` + `RuleEngine`: planning (which rules run per-chunk vs. need a full pass), and that issues are **streamed in batches** (assert multiple `issuesBatch` emissions, incremental fill).
- `FixService`: staging apply/discard; **undo/redo** stack semantics; bulk fix as a **single undoable transaction**; affected-count reporting before bulk ops.
- `DuplicateService`: exact (composite-key hash) and fuzzy (blocking + similarity threshold) grouping with confidence.
- `SchemaService`: validate against schema, infer draft schema, round-trip load/save.
- `DiffService`: structured changeset (cell/row/value level) correctness.
- `ExportService`: streams `Dataset` → fake `Exporter`; optional change-log export.
- `TaskManager`: cancellation tokens honored cooperatively between chunks; cancel yields a clean cancel, not an error.

Fakes are deterministic and record calls so behavior (order, batching, cancellation) is assertable.

---

## 5. Infrastructure / adapter tests

Location: `tests/infrastructure/`. Exercise the real third-party libraries against small committed fixtures.

- **Parsers:** CSV (delimiter/dialect sniffing, quoting, ragged rows, BOM, multiple encodings via charset-normalizer), XLSX (openpyxl read-only streaming, multiple sheets, merged cells, formulas-as-values), XLS (xlrd legacy), JSON (ijson streaming arrays + JSON Lines), XML (lxml iterparse). Assert correct `Dataset` shape and that the **hardened XML parser rejects external entities/DTDs (XXE)**.
- **Exporters:** round-trip parse→export; encoding defaults UTF-8; **CSV/XLSX formula-injection neutralization** (`=`,`+`,`-`,`@` cells escaped); XLSX write-only streaming.
- **Datasets:** Arrow-backed `Dataset` semantics; spill/memory-map path for very large inputs.
- **Persistence:** autosave **atomic write** (temp + rename) and crash-recovery restore; `ConfigStore` typed round-trip over QSettings.

---

## 6. UI tests with pytest-qt

Location: `tests/ui/`. Marked `@pytest.mark.ui`. Use `qtbot`. UI is a thin shell, so these are **smoke + interaction**, not logic re-tests.

- **Smoke:** main window builds; menus/toolbars/docks present; theme switch (light/dark/system) applies without error.
- **Interaction:** open file → grid populates (windowed/virtualized for large models); issue panel **fills incrementally** as `issuesBatch` signals arrive; selecting an issue navigates the grid; running a fix shows the **preview dialog** (diff + affected count) before commit; undo/redo updates the Action History panel.
- **Workers:** signal contracts (`progress`/`issuesBatch`/`finished`/`failed`); cancellation from the UI stops work and re-enables controls; **no Qt access off the main thread** (assert worker payloads are immutable value objects).
- Use `qtbot.waitSignal`/`waitUntil`; never `sleep`. Models are tested against fake/small datasets to keep UI tests fast.

---

## 7. Golden-file regression

Location: `tests/golden/<format>/{input,expected,profiles}/` with a parametrized `test_golden.py`. This is the core guarantee that **cleaning output never silently changes**.

- Each case: a **dirty input file**, a **profile** (rule/option set), and the **expected clean output** (and optionally an expected issues/health snapshot).
- The test runs the full pipeline (parse → validate → fix-all per profile → export) and compares byte/structure-normalized output to `expected`.
- Coverage: one suite per format (CSV, XLSX, JSON, XML) with cases spanning each rule/fixer (whitespace, casing, dates, numbers, encoding, fills, duplicates, schema violations) and tricky inputs (mixed encodings, ragged rows, nested JSON, namespaced XML, locale-formatted numbers/dates).
- **Updating goldens** is deliberate: a `--regen-golden` flag (or `scripts/gen_fixtures.py`) regenerates `expected`, and the diff must be reviewed and justified in the PR. Goldens are normalized (line endings, trailing whitespace, JSON key order policy) to avoid spurious diffs.

```text
tests/golden/csv/
├── input/dates_mixed.csv
├── profiles/dates_mixed.json
└── expected/dates_mixed.csv
```

---

## 8. Property-based testing

Location: `tests/property/`, using **Hypothesis**.

- **Parser round-trip:** for generated tabular data, `export(parse(x))` preserves values (modulo declared normalization) across formats.
- **Rule/fixer invariants:** applying a fixer then its `revert` returns the original `Dataset` state (reversibility) for arbitrary inputs; a fixer's output **passes** the paired rule it satisfies; fixers never introduce new higher-severity issues.
- **Idempotence:** running "Fix All" twice yields the same result as once (no oscillation).
- **Schema constraints:** generated values respect/violate constraints as expected (regex/range/enum/unique).
- Strategies generate edge cases (empty strings, unicode, NaN/None, very long cells, boundary numbers, leap-day dates). Failing examples are captured to the Hypothesis example database and re-run.

---

## 9. Determinism testing

Determinism is contractual (ADR-001). Dedicated tests assert:

- **Run-to-run stability:** validating/fixing the same input twice produces identical `Issue` lists (same order) and identical output. No reliance on `set` iteration order, dict insertion accidents, wall-clock, locale, or RNG.
- **Order independence where specified:** chunk boundaries do not change results (a rule run per-chunk vs. full-pass yields the same issues).
- **No hidden nondeterminism:** tests pin/seed any randomness; locale- and timezone-sensitive logic (date parsing) is given explicit settings and asserted under multiple locales.
- **Cross-platform parity:** golden + determinism tests run on Windows/macOS/Linux in CI to catch path/encoding/line-ending divergence.

---

## 10. Large-file / streaming tests

Validates the streaming guarantees from [../02-architecture/06-large-file-streaming.md](../02-architecture/06-large-file-streaming.md) without committing huge files.

- **Generated, not stored:** big inputs are produced on the fly by `benchmarks/datasets/` generators (deterministic, seeded) into the temp dir.
- **Memory-bounded assertions:** verify parsing/validation use chunked iteration — e.g., assert peak RSS stays under a bound while processing a multi-hundred-MB generated CSV (using `tracemalloc`/RSS sampling), proving no full-file load.
- **Incremental issue streaming:** assert first `issuesBatch` arrives early (supports the <2s first-issue target) and batches continue.
- **Cancellation under load:** cancel mid-stream; assert prompt stop and resource release.
- **Spill/memory-map path:** force the very-large branch and assert correctness equals the in-memory path.

Heavy cases are marked `@pytest.mark.slow` / `@pytest.mark.perf` and gated to nightly/perf runs (see [02-performance-and-benchmarks.md](02-performance-and-benchmarks.md)).

---

## 11. Plugin tests

Location: `tests/plugins/`, with an installable `sample_plugin/` fixture.

- **Discovery:** built-ins self-register via `@register`; third-party plugins discovered via `importlib.metadata.entry_points` groups (`importdoctor.rules`, `.fixers`, `.parsers`, `.exporters`, `.schemas`).
- **Manifest validation:** `plugin.toml` parsed; required fields and **`api_version` compatibility** checked; incompatible plugins rejected with a `PluginError`.
- **Isolation:** a deliberately broken plugin (raises on load/run) **does not crash the app** — failure is contained and surfaced.
- **Permissions / offline guarantee:** a plugin attempting network access without declared permission is blocked; **network is denied by default**.
- **SDK contract:** the sample plugin is built only against `importdoctor_sdk`, proving the public surface is sufficient and stable.

See [../04-plugins/03-plugin-lifecycle-and-security.md](../04-plugins/03-plugin-lifecycle-and-security.md) and [../04-plugins/02-plugin-sdk.md](../04-plugins/02-plugin-sdk.md).

---

## 12. Import-lint boundary test

Location: `tests/architecture/test_import_lint.py`. Runs the `import-linter` contracts in-process and asserts they pass, failing the build on any violation:

- Hexagonal **layer** contract (`ui → application → domain`).
- **Domain purity** forbidden-imports contract (no PySide6/pandas/pyarrow/openpyxl/xlrd/ijson/lxml/charset-normalizer/IO in `domain`).
- **Application is Qt-free**; **infrastructure** does not import `application`/`ui`.

This is the executable form of the boundary rules in [../06-development/02-coding-standards.md §6](../06-development/02-coding-standards.md).

---

## 13. Performance tests

Summarized here; full design in [02-performance-and-benchmarks.md](02-performance-and-benchmarks.md).

- A `benchmarks/` harness (pytest-benchmark + custom memory sampling) measures throughput (rows/s, MB/s), latency (first-issue, end-to-end), and peak memory per operation (parse/validate/fix/export).
- **CI regression gate** compares against committed `benchmarks/baselines/`; a regression beyond tolerance fails the perf workflow.
- Targets: open + validate **1M rows / ~500MB without UI freeze**, **first issues < 2s**, bounded memory via streaming.

---

## 14. Coverage targets

Measured with `coverage` (branch coverage on). Gates enforced in CI per package area:

| Area | Line | Branch | Notes |
|---|---|---|---|
| `domain/` | **≥ 95%** | ≥ 90% | Pure logic — highest bar |
| `application/` | **≥ 90%** | ≥ 85% | Services with fakes |
| `infrastructure/` | ≥ 80% | ≥ 70% | Adapter happy + error paths; some lib edges excluded |
| `ui/` | **smoke** (~50–60%) | — | Thin shell; smoke + key interactions only |
| `importdoctor_sdk/` | ≥ 90% | ≥ 85% | Public contract must be well-covered |

Overall project gate ≥ 85%. Coverage **trend cannot regress** on `main` (ratchet). Coverage of generated/Qt-binding glue may be excluded via `# pragma: no cover` with justification. Coverage alone is insufficient — golden + property + determinism tests guard behavior that line coverage can't.

---

## 15. Test data & fixtures

- **Small committed fixtures** live beside their tests / under `tests/golden/<format>/input/`. Kept minimal and human-readable; documented in a per-folder README where non-obvious.
- **Generated large data** comes from seeded generators in `benchmarks/datasets/` (never committed) so big-file tests are reproducible without bloating the repo.
- **`FakeDataset`** (`tests/fakes/fake_dataset.py`) is the in-memory deterministic backing store for domain/application tests.
- **Fake ports** (`tests/fakes/fake_ports.py`) implement every `domain` Protocol; they record interactions for assertions.
- **Shared fixtures** in `conftest.py`: `make_dataset` factory, temp user-data dir, `qtbot` wiring, profile loaders, network-blocking fixture (asserts no socket use), seeded RNG.
- `.gitattributes` enforces LF and treats golden fixtures so line-ending normalization is consistent cross-platform.

---

## 16. Markers, selection & CI mapping

Custom pytest markers (declared in `pyproject.toml`, `--strict-markers`):

| Marker | Meaning | CI stage |
|---|---|---|
| (none) | fast domain/application units | every push (unit stage) |
| `infra` | adapter tests with real libs | integration stage |
| `ui` | pytest-qt | UI stage (with offscreen Qt platform) |
| `golden` | golden-file regression | golden stage |
| `property` | Hypothesis | unit/integration stage |
| `slow` / `perf` | large-file & benchmarks | nightly + perf gate |
| `plugin` | plugin discovery/isolation | integration stage |

Local quick loop: `pytest tests/domain tests/application` (sub-second-ish). Full: `pytest`. UI in CI runs headless via the Qt offscreen platform plugin (`QT_QPA_PLATFORM=offscreen`). CI stage wiring is detailed in [03-ci-cd.md](03-ci-cd.md).

---

## 17. Open questions / future

- Adopt **mutation testing** (`mutmut`/`cosmic-ray`) for `domain` rules/fixers once the suite stabilizes, to validate test strength beyond coverage.
- A **visual/snapshot** layer for key UI states (carefully, to avoid flaky pixel diffs across OS themes).
- A **fuzzing** corpus for parsers (atheris/Hypothesis-based) targeting malformed CSV/JSON/XML robustness.
- Contract-test harness shipped in the SDK so third-party plugin authors can run our conformance suite against their plugins.
