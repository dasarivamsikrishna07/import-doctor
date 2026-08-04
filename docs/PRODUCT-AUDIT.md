# Import Doctor — Professional Product Design Review

**Date:** 2026-08-04
**Review board:** Architecture, Desktop Eng, PySide6 UI, UX, Product, QA, Security, Accessibility, Enterprise Consulting, Tech Writing, Performance.
**Method:** Evidence-based. Every finding cites file / class / function. Where I did not inspect something, it is stated explicitly.

## Coverage — what I actually inspected

**Directly read this review:** `main.py`, `ui/app/{application,main_window,workspace_controller}.py`, `ui/views/{data_grid_view,issue_explorer_view,validation_view,diff_view}.py`, `ui/models/dataset_table_model.py`, `ui/a11y.py`, `application/engine/{rule_engine,execution_plan}.py`, `application/services/{fix_service,export_service}.py`, `application/commands/command_stack.py`, `application/reporting/doc_generator.py`, `infrastructure/parsers/{csv_parser,detection}.py`, `infrastructure/dataset/arrow_dataset.py` (partial), `infrastructure/rules/required_field.py`, `infrastructure/fixers/whitespace.py`, `infrastructure/duplicates/exact_detector.py` (partial), `infrastructure/exporters/{csv,xlsx}_exporter.py` (grep), `infrastructure/licensing/license_validator.py` (partial), `domain/models/{dataset,export}.py`, `tests/ui/app/test_workspace_controller.py`.

**NOT inspected in depth (do not treat my comments on these as authoritative):** `xlsx_parser.py`, `.xls` path, `json_parser.py`, `xml_parser.py`, parser `base.py`, the JSON/XML/changelog exporter internals, `health_service.py` internals, `theme_manager.py`, `health_panel.py`, `dashboard_view.py`, `import_options_dialog.py`, `export_dialog.py`, `preferences_dialog.py`, `issue_list_model.py`, `bulk_action_bar.py`, `schema_service.py`, `session_service`/`recovery_service` internals, `plugin_loader.py`, `signing.py`, `update_checker.py`, `tuning.py`, the SDK package. Test counts/coverage are taken from prior runs this session (644 tests; ~99% non-UI coverage), not re-run here.

---

## PART 1 — The project, explained to a new developer

**What it is.** A Windows desktop data-quality tool. A business user opens a CSV/Excel/JSON/XML file, the app finds data problems, offers to repair them, and exports a cleaned file. No AI in the engine; everything is deterministic and offline.

**Architecture (hexagonal / ports & adapters).** Four layers, dependencies point inward only, enforced by import-linter contracts:
- `domain/` — pure models and port interfaces (`Dataset`, `Issue`, `Fix`, `RuleRegistry`, `CancellationToken`, …). Imports nothing heavy (no Qt, no pandas). This is the contract everything else obeys.
- `application/` — use cases/services (`ImportService`, `ValidationService`, `FixService`, `ExportService`, `HealthService`, `RuleEngine`, `CommandStack`, reporting). Pure Python, Qt-free.
- `infrastructure/` — concrete adapters implementing domain ports (pyarrow dataset, parsers, exporters, duplicate detector, registry/plugin loader, licensing, crypto, persistence).
- `ui/` — PySide6 widgets, Qt models, worker threads, and the `WorkspaceController` presenter.

**How it starts.** `main.py::run()` → `build_services()` builds the whole object graph (config, logger, rule registry + plugins, import/validation/health/export/session/recovery/license services). `warm_up()` parses a tiny CSV on the **main thread** to initialize pyarrow/charset-normalizer (a WSL deadlock workaround). Then it constructs `ImportDoctorApp` (QApplication + theme), `MainWindow`, and the `WorkspaceController`, wires window signals to controller slots, and enters the Qt event loop. `--check` builds+shows+exits (packaged-build smoke test).

**Data flow (the happy path that works).**
1. User picks a file → `MainWindow.openRequested` → `WorkspaceController.prompt_open()` shows an import-options dialog → `open()`.
2. `ImportPresenter` runs `ImportService` on a `QThread` worker; the CSV is read via a pyarrow streaming reader (`csv_parser.py`) into an Arrow table wrapped by `ArrowDataset`.
3. `_on_parsed()` builds a per-dataset `FixService`, renders the grid (`DataGridView` → `DatasetTableModel`), navigates to "data", and (if enabled) auto-validates.
4. `validate()` → `ValidationPresenter` runs `ValidationService`/`RuleEngine` on a worker; the engine iterates the dataset in chunks, runs CELL/ROW rules, and streams `Issue` batches to `ValidationView`'s issue explorer. `_on_validated()` computes a `HealthScore`.
5. **Fix all** → `fix_all()` groups issues by `rule_id`, and for each rule that has a paired fixer, calls `FixService.bulk_fix()` + `apply()`, mutating the dataset's **staging overlay** through a reversible `EditCommand` on the `CommandStack`. Grid refreshes; re-validates.
6. **Export** → `prompt_export()` → `ExportService` writes the staged dataset atomically via the format's exporter, with formula-injection sanitization.

**Why it's designed this way.** Determinism + offline + reversibility are the product's trust story for regulated business data. Hexagonal layering keeps the engine testable without Qt and lets rules/fixers/parsers/exporters be added as self-registering plugins without touching the core.

**The catch a new dev must know:** only a slice of this is reachable from the UI. Duplicate detection, the diff viewer, undo/redo, sessions, recovery, reporting, and the rule manager are all *built* but *not wired into the running app*. See Parts 8–12.

---

## PART 2 — User journey (as a customer)

- **Launch → Dashboard.** Opens to a dashboard with recent files + open/import. *Expectation met.* (Dashboard internals not deeply inspected.)
- **Import.** File picker → import-options dialog (encoding/delimiter/header). Auto-detection exists (`detection.py`). *Good.* Confusion risk: a non-technical user faced with encoding/delimiter options may not know what to choose; defaults are sensible though.
- **Preview (data grid).** Rows render fast (virtualized). **Problem:** cells with issues are **not highlighted** (`DatasetTableModel.data` only serves `DisplayRole`), and the grid is read-only — so the "preview" doesn't visually connect to the problems, and users can't hand-edit a cell. *Confusing + underwhelming.*
- **Validation.** Issues stream into a filterable table with severity toggles + search; a health score appears. *This screen is genuinely good.* Missing: clicking an issue does nothing visible (no jump-to-cell, no per-issue preview) — `issueSelected` is emitted but not consumed by the controller.
- **Repair (Fix all).** One button. It silently applies whitespace/non-printable fixes and re-validates; health rises. **Problems:** no preview, no affected-count confirmation (violates the project's own rule #8), no per-rule breakdown shown, and it only fixes whitespace/non-printable — mixed casing, bad emails, blanks, duplicates remain.
- **Diff.** *Not in the journey.* `DiffView` exists but is never shown. The user never sees before→after.
- **Export.** Save dialog with per-format filters, correct extension enforced, success confirmation. *Works well.* Missing: no "export a report/audit log alongside" in practice (change-log writer not wired — see Part 11/12).
- **Reports.** *Not in the journey.* `doc_generator` exists but no UI action calls it.
- **Close.** Background tasks stopped cleanly (`closeEvent`). **Problem:** no "you have unsaved changes" prompt even though `FixService.is_dirty()` exists; no session save.

**Net:** the journey is Launch → Import → Preview → Validate → Fix(whitespace) → Export. Four of the eight advertised stops (Diff, Duplicates, Reports, Sessions/Recovery) are dead or absent.

---

## PART 3 — UI review

- **Windows/screens:** 5 registered (`main_window.py`): dashboard, data, validation, duplicates, rules. **Duplicates and Rules are empty dead ends** (fed no data). Diff has no screen at all.
- **Menus:** File (Open/Import/Export/Quit) + View + Ctrl+Shift+P palette. **No Edit menu → no Undo/Redo**, despite a full `CommandStack`. No Help/About.
- **Toolbar:** none observed — actions live on each screen's button row. Acceptable but less discoverable than a persistent toolbar.
- **Buttons:** clear labels ("Validate", "Export…", "Fix all"). Disabled-until-ready is handled (`DataGridView` enables actions after load). Good.
- **Icons:** **no application icon** (removed during packaging); generic window/taskbar icon → looks unfinished.
- **Tables:** virtualized `QTableView` throughout (data grid, issues, diff). Good performance foundation. Data grid lacks any cell styling/severity coloring.
- **Status bar / progress:** status messages wired (`statusChanged` → status bar); a `QProgressBar` exists on the validation screen. Reasonable.
- **Notifications / error dialogs:** errors surface via `errorRaised` → status text; export success uses a modal `QMessageBox`. **No consistent error-dialog pattern** for failures (they go to the status bar, easy to miss).
- **Confirmation dialogs:** export overwrite is an option flag; **Fix all has no confirmation.**

**Consistency/typography/spacing/colors:** driven by a single QSS theme (`base.qss`; `theme_manager.py` not deeply inspected). Layouts use standard Qt box layouts — alignment/spacing are conventional, not custom-designed. It reads as *clean but generic Qt*, not a distinctively "commercial" visual identity.

**Would users enjoy it?** Competent and uncluttered, yes; delighted, no. **Confusion:** empty Duplicates/Rules screens and the silent, whitespace-only Fix all will confuse. **Does it feel commercial?** Feels like a solid internal tool / late beta, not a polished paid product — mainly because of the dead screens, missing icon, and the preview→fix→diff loop being incomplete.

---

## PART 4 — User experience

- **Clicks to clean a file:** Open → (options) OK → auto-validate → Fix all → Export → (options) Save ≈ 5–6 clicks. *Low friction for the happy path.* But the result is only whitespace-clean.
- **Cognitive load:** the import-options dialog (encoding/delimiter/header) is the one place a non-technical HR/accounting user may stall. Everything else is button-obvious.
- **Empty states:** dashboard "no recent files" and validation "idle" are fine; **Duplicates screen's permanent "No duplicates detected" is a false/empty state** because detection never runs.
- **Loading states:** worker threads + status messages + progress bar — good; UI stays responsive.
- **Success states:** clear (status + modal confirm on export).
- **Failure states:** weak — errors land in the status bar, no actionable dialog, no retry.
- **Undo/Redo:** *built, not exposed.* Major UX/trust gap for a data tool.
- **Preview/Diff:** *built, not exposed.* Users can't see what a fix will do before it happens.
- **Trust/confidence/feedback:** the `Fix` model even carries a `confidence` value (`whitespace.py:40`) — never shown. No "we changed 12 cells across 5 columns, here's the list."
- **Recovery:** `RecoveryService.poll()` only logs on startup; no user-facing "restore your work?" prompt.

**Can beginners/HR/accountants use it?** For trim-whitespace-and-export, yes. For the data problems they actually have (dupes, blanks, formats), no — those aren't offered.

---

## PART 5 — Accessibility

- **Helpers exist** (`a11y.py`): `set_accessible` (names/descriptions), `set_tab_order`, `apply_font_scale` (0.8×–2.0×, absolute sizing, WCAG 1.4.4-aware). Good primitives.
- **Applied?** Partially — some accessible names are set (`data_grid_view.py:41`, `issue_explorer_view.py:61-62`). I did **not** confirm `apply_font_scale` or `set_tab_order` are actually invoked at startup (not called in `application.py`; `theme_manager`/settings path not inspected). If unwired, the font-scale setting does nothing.
- **Keyboard-only:** menus + Ctrl+O/E/Q + palette are keyboard-reachable; per-screen focus order not explicitly pinned everywhere → tab order relies on construction order in most views.
- **High-DPI:** Qt 6 enables high-DPI scaling by default; no explicit rounding-policy set observed. Likely acceptable, not verified on a 4K display.
- **Color blindness / contrast:** severity is conveyed by text in the issue table (good — not color-only), but the theme's contrast ratios were not measured. Data grid has no color coding at all.
- **Screen readers:** accessible names on key tables help; unlabeled buttons/dialogs not audited.
- **Older / low-vision / non-technical users:** the font-scale feature (if wired) helps; the read-only, uncolored grid and the encoding/delimiter dialog are the main barriers.

**Verdict:** better accessibility scaffolding than most desktop apps, but I could not confirm it's fully wired, and the data grid's lack of visual issue-marking hurts low-vision and novice users most.

---

## PART 6 — Import engine

- **Formats:** CSV/TSV (pyarrow, inspected), XLSX/XLS, JSON, XML (adapters exist; **not inspected in depth**).
- **Encoding:** BOM-authoritative then charset-normalizer, UTF-8 fallback (`detection.detect_encoding`). Solid.
- **Delimiter detection:** column-count-consistency heuristic over ≤50 lines (`detect_delimiter`). Reasonable, bounded.
- **Header detection:** "first row has no numeric-looking cells → header," defaults True when ambiguous (`detect_has_header`). Fine for the target audience.
- **Blank rows / empty file:** empty file yields an `empty_input_issue` rather than a crash (`csv_parser._read`). Good.
- **Large files / streaming / memory:** the CSV **reader** streams batches, BUT the dataset wraps a single fully-materialized `pa.Table` (`arrow_dataset.py`, `self._table`). So peak memory ≈ whole file in Arrow form. **Streaming import, non-streaming working set.** Fine for typical extracts; a hard ceiling for very large files.
- **Error handling / recovery:** **per-row recovery is NOT implemented** — `csv_parser.py:7-9` documents that a malformed row raises `ParseError` regardless of `on_bad_row`. So one bad row can fail the whole import with no salvage. *This is the biggest import-engine gap for messy real-world files.*
- **Severity:** Medium–High (a corrupt line in a 100k-row export blocks the whole file).
- **Recommendation:** implement the documented pandas per-row-recovery fallback so bad rows are quarantined, not fatal.

---

## PART 7 — Validation engine

- **How it runs:** `RuleEngine.run` builds a deterministic plan (rules sorted by id), iterates chunks, executes rules, streams issues, and computes per-rule `RuleResult`s. Clean and testable.
- **Scope coverage — key limitation:** only **CELL and ROW** rules execute. **COLUMN aggregate and CROSS_ROW/DATASET (finalize) execution are deferred/not implemented** (`rule_engine.py:9-12, 138`). This means whole classes of validation — uniqueness, cross-row consistency, column-level statistics — **cannot run through the engine today.**
- **Rules that ship (3):** `whitespace.trim` (WARNING), `validity.non-printable` (WARNING), `completeness.required-field` (ERROR, but only fires when `required_columns` param is supplied — which the UI never supplies).
- **Does the UI expose/configure rules?** No. `validate()` passes no params; the Rules screen is unwired; there's no way to enable/disable rules or set required columns.
- **False positives/negatives:** whitespace/non-printable are precise (low FP). **False negatives are the story:** dupes, blanks (without schema), bad emails/dates/numbers, out-of-range values, referential issues — none detected.
- **Edge cases:** deterministic and cancellation-aware; solid where it runs.
- **Severity:** High — a "validation engine" that ships 3 cell rules and can't do cross-row checks is far short of the product promise.

---

## PART 8 — Repair engine

- **Design:** excellent. `FixService` proposes a non-mutating `FixPreview` (with `per_rule` counts, affected cells/rows, and old/new values), then `apply()` re-reads current values, builds a reversible `EditCommand`, and commits to a `CommandStack`. Source file never touched; staging overlay only.
- **Safe / predictable / reversible:** yes — reversibility is real and tested; `CommandStack` supports undo/redo/jump/dirty.
- **Visible / previewable:** the *capability* is there (preview + diff model), but **not surfaced** — `fix_all` applies immediately with no preview and discards the preview object.
- **Undo in the app:** **not reachable** (no Edit menu / no Ctrl+Z; DiffView with undo buttons never shown).
- **Batch support:** yes (`bulk_fix`).
- **Risk of damaging good data:** low for the two fixers that exist (idempotent, confidence 1.0), and reversible — but because there's no preview/confirm, users apply blind.
- **Coverage:** only 2 fixers (`whitespace`, `non_printable`). No case/format/date/email/fill fixers; `required-field` has `has_fixer=False`; there is **no DROP_ROW capability** (the `Dataset` port has no delete), so dedupe-removal is impossible.
- **Severity:** Critical for coverage; the *engine quality* is A, the *repair catalogue and its exposure* is D.

---

## PART 9 — Preview / Diff

- **What exists:** `DiffView` + `DiffTableModel` render a `Changeset` as before/after with undo/redo buttons and an affected-count summary. `FixPreview.changeset` carries `old_value`/`new_value`; `Fix` carries `confidence`.
- **What the user sees:** **nothing** — `DiffView` is not added to any screen and `fix_all` never routes through it.
- **Original → changed → reason → rule → confidence → impact:** original/changed/rule/impact are all *available in the data model*; **reason and confidence are not rendered anywhere**, and the diff itself isn't shown.
- **Would users trust the repair?** As shipped, no — repairs happen invisibly. The irony is the trust-building UI is fully built and one wiring step away.
- **Severity:** High (trust-critical, low effort to fix).
- **Recommendation:** show `DiffView` (or a confirm dialog built from `FixPreview`) before `apply`; render confidence and per-rule impact.

---

## PART 10 — Duplicates

- **Detection:** `ExactDuplicateDetector` (exact tier only; fuzzy documented as future). Works at the engine level.
- **Review UI:** `DuplicateReviewView` exists and can render groups/survivor/duplicate roles.
- **Wired?** **No.** `DuplicateService` is never constructed in `main.py`'s `Services`; the controller never calls detection or populates the view. The Duplicates screen permanently shows "No duplicates detected."
- **Merge / delete / ignore / restore / export:** the view exposes merge/ignore *intent*, but there is **no row-deletion capability in the `Dataset` port** (`dataset.py` has no delete), so *removing* duplicates is not implementable today; merge/restore flows are not wired end-to-end.
- **Complete?** No — this is the single largest gap between the product's promise and its reality. Detection + review exist; the connective tissue and the remove/merge mutation do not.
- **Severity:** Critical.

---

## PART 11 — Export engine

- **Formats:** CSV/TSV, XLSX, JSON, XML, plus a changelog exporter (CSV/XLSX/JSON/XML + changelog present; only CSV/XLSX internals inspected).
- **Atomic writes:** yes (temp + rename) per project rules; source never mutated.
- **Formula/CSV injection safety:** yes — `sanitize_formula` applied in CSV and XLSX exporters, default `FormulaSafety.PREFIX_QUOTE`. Verify JSON/XML paths (not inspected).
- **Encoding / BOM / delimiter / null repr / column selection/order:** all supported via `ExportOptions`.
- **Change-log / audit sidecar:** `ExportService` supports emitting a change-log when a `ChangeLogWriter` is injected and `emit_change_log` is set — **but `main.py:82` builds `ExportService(registry)` with no writer**, so the audit sidecar is **disabled in the running app** even though the option and a `ChangelogExporter` exist.
- **Cosmetic options** (`autofit_columns`, `number_formats`, XSD hints): accepted but not rendered (`export.py` docstring) — silent no-ops.
- **File naming:** suggests `<name>-cleaned.csv`, enforces correct extension. Good.
- **Large exports:** streamed with `chunk_rows` (default 50k). Reasonable.
- **Data loss:** low risk (staging preserves source; atomic writes). Column drop only if user selects a subset.
- **Severity:** Medium — the export *engine* is strong; the gaps are the un-wired audit log and the accept-but-ignore options.

---

## PART 12 — Reporting

- **What exists:** `doc_generator.py` — deterministic Markdown for a **rule reference**, a **validation report** (health, by-severity, by-rule), and **system info**. Pure functions, well-formed.
- **Wired?** **No** — nothing in `ui/` or `main.py` calls these.
- **Business usefulness:** a validation/QA report is a real B2B selling point (hand it to a manager/auditor). Built and stranded.
- **Professional appearance / charts / stats:** Markdown text only — no charts, no PDF, no branding. Adequate for an audit trail, not a polished management report.
- **Compliance:** the deterministic, offline, reversible story supports compliance narratives, but there's no signed/PDF report or retention feature.
- **Severity:** High (built value, zero exposure).

---

## PART 13 — Code quality

- **Architecture / layering / dependency direction:** exemplary; enforced by import-linter contracts. Domain is pure.
- **SOLID / DRY:** services are single-responsibility; fixers/rules paired by id and self-registering; shared parser lifecycle in a base class. Little duplication seen.
- **Naming:** canonical and consistent (`Dataset`, `Issue`, `Fix`, `FixCommand`, `RuleRegistry`, …).
- **Complexity / large functions:** functions are small and focused (e.g., `rule_engine.run`, `fix_service._build_preview`). No god-objects observed.
- **Dead / unreachable code:** significant amount is *reachable in tests but not from the app* — `DiffView`, `DuplicateService`, `RuleManagerView`, `doc_generator`, `CommandStack` (undo/redo), change-log export. Not "dead" in the lint sense, but **stranded product code**.
- **Typing / gates:** `mypy --strict`, ruff, black, import-linter all in force.
- **Severity:** Code quality is A. The problem isn't the code; it's that a quarter of it isn't plugged in.

---

## PART 14 — Architecture scalability

- **100 / 500 validation rules:** supported in principle — self-registering rules, deterministic plan, streaming execution. **Caveat:** COLUMN/CROSS_ROW/DATASET execution is unimplemented, so any rule needing those scopes won't run until the finalize phase is built.
- **100 repair rules:** supported (registry pairing); needs the missing fixer scopes (e.g., DROP_ROW) for some classes.
- **Plugins:** entry-point based loader + SDK + `plugin.toml`; network-blocked by default (enforcement not re-verified). Good foundation.
- **Enterprise edition / licensing:** Ed25519 offline licensing designed; **no public key wired, no feature gating in UI** → not enforceable today.
- **CLI version:** `build_services()` is headless and Qt-free — a CLI is very achievable on the existing engine. Strong.
- **REST API / Cloud / Multi-user:** the engine is pure and embeddable, but it's built around a single in-memory dataset and desktop assumptions; a service tier would need a session/stateless redesign. Contradicts the "no data leaves the machine" promise unless self-hosted.
- **Future AI integration:** ADR-001 forbids AI in the *core* engine; AI could live as an optional advisory adapter outside the deterministic core without violating that.
- **Would I redesign anything?** Not the architecture — it's sound. I'd (a) implement the finalize/COLUMN phase, (b) add a reversible row-drop to the `Dataset` port, (c) treat "wire what's built" as the priority over any new subsystem.

---

## PART 15 — Performance (estimates; not benchmarked this review)

- **Startup:** modest overhead from `warm_up()` (tiny parse+validate on main thread) + theme; sub-second to a couple seconds expected. Acceptable.
- **1k / 10k rows:** instant parse, validate, fix, export. Grid virtualized.
- **100k rows:** fine on a normal machine; whole table in RAM (Arrow is compact); validation is O(cells) streaming.
- **1M rows:** parse streams but the **full Arrow table resides in memory**; feasible on 8–16 GB for narrow tables, risky for wide/large ones. UI grid stays virtualized. Export streams. Validation is linear.
- **CPU:** heavy work on worker threads → UI stays responsive; per-cell Python loop in `_iter_units` is the main cost at scale.
- **I/O:** atomic temp+rename; pyarrow native read is fast.
- **Bottlenecks:** (1) full-table materialization = memory ceiling; (2) pure-Python per-cell rule loop; (3) `to_pylist()` conversions per batch. None fatal for target file sizes; all matter at the "1M rows" claim.
- **Recommendation:** publish an honest supported-size envelope; if large files are in scope, add a paged/mmap dataset and consider vectorized rule paths.

---

## PART 16 — Security

- **CSV / formula injection:** mitigated on CSV+XLSX export (`sanitize_formula`, default prefix-quote). Verify JSON/XML.
- **Path traversal:** exports go where the user's save dialog points; no evidence of unsafe path joining, but not specifically audited.
- **Temp files:** `warm_up` writes to the system temp dir with a fixed name (`importdoctor-warmup.csv`) and unlinks it — low risk, but a predictable temp name is a minor hygiene nit.
- **Unsafe exports / overwrite:** overwrite is explicit via option; atomic writes prevent partial files.
- **Recovery / logging:** local only, path-redacted logs; recovery journal is local. Good privacy posture.
- **Privacy / offline:** genuinely offline; only optional signed update check uses the network. Strong, defensible selling point.
- **Exception handling:** typed errors caught at the service boundary; errors surfaced without raw stack traces. Good — but user-facing failures are under-surfaced (status bar only).
- **Licensing integrity:** Ed25519 verification designed correctly (local, offline); **but no key is bundled → licensing is inert.**
- **Severity:** Security posture is B+. Main gaps: inert licensing, unverified JSON/XML sanitization, predictable temp name.

---

## PART 17 — Testing

- **Coverage:** 644 tests, ~99% non-UI line coverage (UI + `main.py` omitted); golden fixtures for parsers/exporters/fixers; reversibility and determinism tested. Excellent for the engine.
- **UI tests:** `test_workspace_controller.py` covers open/validate/fix/export with fakes + one real fix-service path. **No tests for Duplicates, Rules, or Diff screens** (because unwired).
- **Integration tests:** no end-to-end "known dirty file → known clean file" product-level assertion; only unit-level goldens.
- **Regression / golden:** strong at unit level.
- **Stress / performance tests:** none observed (no large-file or memory-ceiling tests).
- **Recommendation:** add product-level integration tests once features are wired (they double as living proof of the value prop) and at least one large-file stress test to pin the memory envelope.

---

## PART 18 — Product management view

- **Would businesses buy this today?** No. The first real file still exports with duplicates, blanks, and mixed formats intact, and three menu items lead to empty screens.
- **Would HR teams use it?** They'd want dedupe + required-field fill + format normalization — none of which are offered end-to-end yet.
- **Would enterprises trust it?** The determinism/offline/reversibility/audit story is exactly what enterprises want — but the audit report and change-log aren't wired, and there's no signing/installer, so trust artifacts are missing.
- **Would people pay?** Not for the current whitespace-cleaner. They would pay for the *promised* product, which is ~1 month of wiring + a handful of fixers away.
- **Vs. professional desktop software:** competitive on architecture/privacy; behind on feature coverage, polish (icon, diff, reports), and installer/signing.
- **Would it survive the market?** As-is, no. With Parts 1–3 of the roadmap below, plausibly yes in a focused niche (offline, privacy-first data cleaning for regulated SMBs).

---

## PART 19 — What is missing

**Critical**
- Duplicate detection→review→remove wired end-to-end (needs row-drop in `Dataset` port). (Parts 8, 10)
- Normalization fixers: case, collapse-internal-whitespace, email, date, number. (Part 8)
- Preview + affected-count confirmation before Fix all; wire `DiffView`. (Parts 8, 9)
- Required-columns/schema UI + a blank-fill/flag fixer. (Part 7)

**High**
- Undo/Redo exposed in the UI (Edit menu / Ctrl+Z). (Part 8)
- CROSS_ROW/COLUMN/finalize execution in the rule engine (uniqueness, cross-row). (Part 7)
- Reporting wired (validation report / rule reference export). (Part 12)
- Change-log/audit sidecar wired (`ChangeLogWriter` injected). (Part 11)
- Per-row import recovery (don't fail the file on one bad row). (Part 6)
- Sessions save/open + crash-recovery prompt. (Parts 2, 4)
- Enforceable licensing (bundle key + feature gating) OR drop the paid framing. (Parts 14, 16)

**Medium**
- Problem-cell highlighting in the data grid + jump-from-issue-to-cell. (Parts 2, 3)
- Code-sign the exe + real installer (MSI/NSIS) + proven auto-update. (Part 16)
- Application icon + visual identity pass. (Part 3)
- Honest large-file/memory envelope (or paged dataset). (Part 15)
- Confirm accessibility helpers (font-scale, tab order) are actually applied. (Part 5)
- Hide accept-but-ignored export options. (Part 11)

**Low**
- Consistent error-dialog pattern (not just status bar). Help/About menu. Predictable temp-file name. Per-rule fix summary after Fix all.

**Future ideas**
- Fuzzy duplicate tier; column-type inference + coercion rules; reference-data/lookup validation; profile/quality dashboard; scheduled/CLI batch cleaning; rule packs per vertical (HR/ERP/CRM).

**Dream features**
- Optional AI *advisory* adapter (outside the deterministic core) suggesting rules/mappings; template/mapping memory per source system; PDF compliance reports; team rule-pack sharing.

---

## PART 20 — Roadmap

- **v1.0 (the sellable minimum, ~1 month):** wire duplicates end-to-end (+ row-drop); ship case/whitespace/email/date/number + blank-fill fixers; preview+confirm+DiffView; required-columns UI; undo/redo in UI; validation report export; app icon; code-sign + installer. *This is the product.*
- **v1.1:** CROSS_ROW/COLUMN rule execution (uniqueness, cross-field); change-log/audit sidecar; sessions + recovery prompt; problem-cell highlighting + jump-to-cell; per-row import recovery; large-file envelope/paging.
- **v2.0:** fuzzy dedupe; type-inference + coercion; rule packs per vertical; profiling dashboard; PDF reports; CLI batch mode (engine already supports it).
- **Enterprise:** enforceable licensing + feature gating; signed reports/retention; centralized rule-pack distribution; admin defaults/policies.
- **Cloud (only if self-hostable to preserve privacy):** stateless engine service + REST API; multi-user rule libraries.
- **Plugins:** publish the SDK, sample rule/fixer/exporter plugins, and a plugin-permission UI.

---

## PART 21 — Scorecard (out of 10)

| Area | Score |
|---|---|
| Architecture | 9 |
| Maintainability | 9 |
| Code Quality | 9 |
| UI | 5 |
| UX | 4 |
| Accessibility | 5 |
| Workflow | 5 |
| Validation Engine | 4 |
| Repair Engine | 5 (design 9 / coverage+exposure 3) |
| Duplicate Handling | 2 |
| Export | 7 |
| Reports | 3 |
| Performance | 6 |
| Testing | 8 |
| Security | 7 |
| Commercial Readiness | 3 |
| Ease of Use | 6 |
| Professional Appearance | 5 |
| Scalability | 7 |
| **Overall Product** | **5** |

---

## PART 22 — Final verdict

1. **Approve for release?** No — not as a paid product. It would ship with three empty screens and a "cleaner" that only trims whitespace.
2. **Would I invest?** Yes, conditionally — because the hardest, most expensive parts (architecture, engine, safety, testing, packaging pipeline) are done and done well; the remaining work is integration and a handful of fixers, which is a fundable, low-risk sprint.
3. **Would businesses pay for it?** Not today. For the v1.0 above, yes — in the privacy-first / offline / regulated-SMB niche.
4. **What's preventing excellence?** Not quality — *coverage and wiring.* ~25% of the product exists only in the engine/tests and never reaches the user, and the shipping repair set is one fixer deep.
5. **Biggest strengths:** clean hexagonal architecture; deterministic, reversible, offline-by-design engine; strong test discipline; a real, working import→validate→fix→export loop; genuine privacy story.
6. **Biggest weaknesses:** duplicates/diff/undo/reports/recovery all built-but-unwired; whitespace-only repairs; no problem-cell visualization; validation limited to cell/row scope; inert licensing; unsigned build/no installer.
7. **Stage:** **Beta** — feature-complete *engine*, incomplete *product*. (Prototype for the parts that aren't wired; RC-quality only for the whitespace path.)
8. **If I had one month:** Build **the trustable cleaning loop end-to-end for the top 5 problems.** In order: (1) wire duplicate detect→review→**remove** (add reversible row-drop to the `Dataset` port); (2) ship case/whitespace-collapse/email/date + blank-fill fixers; (3) route every fix through preview + affected-count confirm + `DiffView` and expose Undo/Redo; (4) wire the validation report export; (5) add an app icon, code-sign, and an installer. That converts this from an impressive engine into a product a business would pay for — without touching the architecture.

**Brutally honest one-liner:** You have built an A-grade *engine* and a C-grade *product on top of it*; the month ahead is not about writing hard code, it's about connecting the excellent code you already wrote.
