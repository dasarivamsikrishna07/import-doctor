# Functional Requirements

**Document:** 01-requirements/01-functional-requirements.md
**Status:** Draft v1.0
**Last updated:** 2026-06-28
**Related:** [02-non-functional-requirements.md](02-non-functional-requirements.md), [03-supported-formats.md](03-supported-formats.md), [../00-overview/01-product-vision.md](../00-overview/01-product-vision.md), [../02-architecture/01-architecture-overview.md](../02-architecture/01-architecture-overview.md), [../03-engine/01-rule-engine.md](../03-engine/01-rule-engine.md), [../03-engine/06-fix-engine.md](../03-engine/06-fix-engine.md)

## Purpose

This document enumerates the functional requirements (FR) of **Import Doctor**, an offline-first desktop Data Quality Platform that imports, validates, and repairs tabular data files and exports clean output. Each requirement is uniquely identified (`FR-###`), assigned a release priority (MVP / v1.1 / Future), and given testable acceptance criteria. These requirements drive the architecture in [`../02-architecture/`](../02-architecture/01-architecture-overview.md), the engines in [`../03-engine/`](../03-engine/01-rule-engine.md), and the test strategy in [`../07-quality/01-testing-strategy.md`](../07-quality/01-testing-strategy.md).

## Conventions

- **Priority** values:
  - **MVP** — required for the first commercial release.
  - **v1.1** — required for the first feature update; designed-for in MVP architecture.
  - **Future** — roadmapped; must not be precluded by MVP design.
- **Statement** uses RFC 2119 keywords (MUST / SHOULD / MAY).
- **Acceptance criteria** are written so a tester (human or automated, see [`../07-quality/01-testing-strategy.md`](../07-quality/01-testing-strategy.md)) can decide pass/fail without interpretation.
- All behavior is **deterministic** and **offline** by default (see [ADR-001](../09-adr/ADR-001-no-ai-in-core.md) and [`../02-architecture/11-security-and-privacy.md`](../02-architecture/11-security-and-privacy.md)).

## Table of Contents

1. [Import](#1-import)
2. [Parsing & Format Detection](#2-parsing--format-detection)
3. [Validation](#3-validation)
4. [Rule Engine](#4-rule-engine)
5. [Custom Rules](#5-custom-rules)
6. [Duplicate Detection](#6-duplicate-detection)
7. [Schema Validation](#7-schema-validation)
8. [Health Score](#8-health-score)
9. [Fix Engine (Auto / Bulk)](#9-fix-engine-auto--bulk)
10. [Preview & Diff](#10-preview--diff)
11. [Undo / Redo](#11-undo--redo)
12. [Session Management](#12-session-management)
13. [Crash Recovery](#13-crash-recovery)
14. [Export](#14-export)
15. [Plugins & SDK](#15-plugins--sdk)
16. [UI — Issue Explorer & Filters](#16-ui--issue-explorer--filters)
17. [Theming & Dark Mode](#17-theming--dark-mode)
18. [Keyboard Shortcuts & Command Palette](#18-keyboard-shortcuts--command-palette)
19. [Configuration](#19-configuration)
20. [Requirements Traceability Summary](#20-requirements-traceability-summary)

---

## 1. Import

Covers acquiring a source file into a working **Session** without mutating the original. See [`../02-architecture/09-session-management.md`](../02-architecture/09-session-management.md).

| ID | Statement | Priority |
|----|-----------|----------|
| FR-001 | The application MUST allow the user to open a local file via a native file-open dialog, command (`Ctrl+O`), and command palette. | MVP |
| FR-002 | The application MUST allow opening a file by drag-and-drop onto the main window. | MVP |
| FR-003 | The application MUST support opening files of the formats CSV, TSV, XLSX, XLS, JSON, JSON Lines, and XML (see [03-supported-formats.md](03-supported-formats.md)). | MVP |
| FR-004 | The application MUST NOT modify, lock for write, or move the original source file at any time; all changes occur in an in-memory staging layer (see [`../03-engine/06-fix-engine.md`](../03-engine/06-fix-engine.md)). | MVP |
| FR-005 | The application MUST present a per-format import-options step (e.g., delimiter, encoding, header row, sheet selection) before or immediately after load, with sensible auto-detected defaults. | MVP |
| FR-006 | The application MUST stream large files during import (never require loading the whole file into memory at once); see [`../02-architecture/06-large-file-streaming.md`](../02-architecture/06-large-file-streaming.md). | MVP |
| FR-007 | The application MUST allow the user to cancel an in-progress import via a cooperative cancellation token without leaving partial state visible as if complete. | MVP |
| FR-008 | The application MUST maintain a "Recent files" and "Recent sessions" list, opened via menu and command palette. | MVP |
| FR-009 | The application SHOULD allow re-opening the same source with different import options without re-selecting the file. | v1.1 |
| FR-010 | The application MAY allow opening multiple files/datasets in separate tabs or windows. | Future |
| FR-011 | The application MAY support a "watch folder" / re-import on source change workflow for repeated imports. | Future |

**Acceptance criteria (selected):**
- **FR-001/002/003:** Opening a sample of each supported format by dialog, palette, and drag-and-drop produces a populated data grid with the correct row/column counts within the performance bounds of [NFR-001](02-non-functional-requirements.md#1-performance).
- **FR-004:** A byte-for-byte hash of the source file is identical before open, after applying fixes, and after closing the session (verified in a golden-file regression test).
- **FR-006:** Importing a 1M-row / ~500MB CSV never exceeds the configured memory ceiling ([NFR-003](02-non-functional-requirements.md#3-memory-bounds)).
- **FR-007:** Cancelling mid-import returns the UI to a clean idle state with a clear message and no partially-rendered "ready" view.

---

## 2. Parsing & Format Detection

Format-specific parsing is confined to `infrastructure/parsers/`; each implements the `Parser` port and streams into a `Dataset` (see [`../03-engine/09-parsers.md`](../03-engine/09-parsers.md) and [ADR-004](../09-adr/ADR-004-parsing-libraries.md)).

| ID | Statement | Priority |
|----|-----------|----------|
| FR-020 | The application MUST auto-detect file format from extension and content sniffing, and allow manual override of the detected format. | MVP |
| FR-021 | The application MUST detect text encoding via `charset-normalizer` and handle BOM (UTF-8/16/32) correctly, with a manual encoding override. | MVP |
| FR-022 | For delimited text, the application MUST sniff the delimiter and quoting dialect, with manual override of delimiter, quote char, escape char, and header presence. | MVP |
| FR-023 | The application MUST surface a clear, plain-language `UnsupportedFormatError` (not a stack trace) when a file cannot be parsed, with detail written to the log (see [`../02-architecture/07-error-handling-and-logging.md`](../02-architecture/07-error-handling-and-logging.md)). | MVP |
| FR-024 | For XLSX/XLS the application MUST enumerate worksheets and allow the user to choose which sheet(s) to load. | MVP |
| FR-025 | For JSON/XML the application MUST flatten nested structures into a tabular `Dataset` using a documented, deterministic flattening strategy, configurable record path. | MVP |
| FR-026 | The application MUST report and recover from malformed records (ragged rows, bad quoting, invalid encoding bytes) by surfacing them as parse-level issues rather than aborting the whole import where feasible. | MVP |
| FR-027 | The application MUST present a parse preview (first N rows) so the user can validate import options before full load. | MVP |
| FR-028 | The application SHOULD infer per-column data types from a sample after parse, with manual type override. | v1.1 |

**Acceptance criteria (selected):**
- **FR-020/021/022:** A CSV saved with `;` delimiter, Windows-1252 encoding, and a UTF-8 BOM variant are each detected correctly; overriding the delimiter re-parses correctly.
- **FR-024:** A 3-sheet workbook lets the user load any single sheet or all sheets; the chosen sheet name is recorded in the session.
- **FR-026:** A CSV with 5 ragged rows imports the valid rows and lists exactly 5 parse issues in the issue explorer.

---

## 3. Validation

Validation runs rules over the `Dataset` and streams `Issue` batches to the UI (see [`../03-engine/01-rule-engine.md`](../03-engine/01-rule-engine.md)).

| ID | Statement | Priority |
|----|-----------|----------|
| FR-040 | The application MUST run validation automatically after import and on demand (re-validate command). | MVP |
| FR-041 | Validation MUST stream `Issue`s to the UI in batches so results appear incrementally; the first issues MUST be visible within the time bound of [NFR-001](02-non-functional-requirements.md#1-performance). | MVP |
| FR-042 | Each `Issue` MUST carry `rule_id`, `severity` (ERROR/WARNING/INFO), a plain-language `message`, a `location` (sheet/row/column/cell as applicable), and an optional `suggested_fix`. | MVP |
| FR-043 | Validation MUST run on background `QThread` workers and never freeze the UI (see [`../02-architecture/05-concurrency-and-threading.md`](../02-architecture/05-concurrency-and-threading.md)). | MVP |
| FR-044 | The user MUST be able to cancel a validation run at any time; partial results already produced remain inspectable and are clearly marked as partial. | MVP |
| FR-045 | Validation results MUST be deterministic: identical input + identical rule configuration yields identical issues in identical order (see [ADR-001](../09-adr/ADR-001-no-ai-in-core.md)). | MVP |
| FR-046 | The application MUST display aggregate validation summary counts (errors/warnings/info, affected rows/columns). | MVP |
| FR-047 | The application MUST re-run only the affected validation after a fix is applied (incremental re-validation) where the rule scope permits. | v1.1 |

**Acceptance criteria (selected):**
- **FR-045:** Running validation twice on the same file with the same profile produces identical `Issue` lists (byte-equal serialized form) — enforced by golden-file test.
- **FR-041:** On a 1M-row file the first issue batch renders in < 2s (tracked in CI benchmarks, [`../07-quality/02-performance-and-benchmarks.md`](../07-quality/02-performance-and-benchmarks.md)).

---

## 4. Rule Engine

See [`../03-engine/01-rule-engine.md`](../03-engine/01-rule-engine.md) and the catalog [`../03-engine/02-validation-rules-catalog.md`](../03-engine/02-validation-rules-catalog.md).

| ID | Statement | Priority |
|----|-----------|----------|
| FR-060 | Rules MUST be independent, declarative objects implementing the `Rule` port, registered in a `RuleRegistry`. | MVP |
| FR-061 | The engine MUST support rule scopes: cell-level, column-level, row-level, cross-row (e.g., duplicates), and dataset-level. | MVP |
| FR-062 | The engine MUST plan execution, distinguishing rules runnable per-chunk from rules requiring a full pass, to honor streaming and memory bounds. | MVP |
| FR-063 | Rules MUST be configurable via typed parameters and individually enable/disable-able per session and per saved **profile**. | MVP |
| FR-064 | A `Rule` and its paired `Fixer` MUST be associated by `rule_id`. | MVP |
| FR-065 | The application MUST ship a catalog of built-in rules covering at minimum: missing/null values, type mismatch, format violations (email/phone/date/number), range/length bounds, allowed-value/enum, whitespace/casing/encoding artifacts, uniqueness, referential/cross-column consistency, and structural issues (ragged rows). | MVP |
| FR-066 | The user MUST be able to save and load a **profile** (named set of enabled rules + parameters + options). | MVP |
| FR-067 | The engine MUST isolate rule failures: a single rule raising an exception MUST NOT abort the whole validation run; it is logged and surfaced as a degraded-rule notice. | MVP |
| FR-068 | The application SHOULD allow ordering/priority hints among rules where output depends on sequence. | v1.1 |

**Acceptance criteria (selected):**
- **FR-063/066:** Disabling a rule and saving a profile, then re-opening, restores the exact enabled set and parameters.
- **FR-067:** A deliberately throwing test rule produces a degraded-rule notice while all other rules still emit issues.

---

## 5. Custom Rules

| ID | Statement | Priority |
|----|-----------|----------|
| FR-080 | The application MUST allow users to define custom rules without writing code, via a parameterized rule template (e.g., regex match, range, allowed values, required-if, column comparison). | MVP |
| FR-081 | Custom no-code rules MUST be saveable within a profile and shareable as part of an exported profile file. | MVP |
| FR-082 | The application MUST allow advanced users to add code-based custom rules via the Plugin SDK (see [Section 15](#15-plugins--sdk) and [`../04-plugins/02-plugin-sdk.md`](../04-plugins/02-plugin-sdk.md)). | v1.1 |
| FR-083 | Custom rules MUST be validated for well-formedness (valid regex, sane ranges) at definition time with clear error messages. | MVP |
| FR-084 | A custom rule MAY declare an associated parameterized fixer (e.g., replace-with, trim, reformat). | v1.1 |

**Acceptance criteria (selected):**
- **FR-080:** A user creates a "Postal code must match `^\d{5}$`" rule via the UI; running validation flags non-matching cells with a plain-language message.
- **FR-083:** Entering an invalid regex shows an inline error and prevents saving the rule.

---

## 6. Duplicate Detection

See [`../03-engine/03-duplicate-detection.md`](../03-engine/03-duplicate-detection.md).

| ID | Statement | Priority |
|----|-----------|----------|
| FR-100 | The application MUST detect exact duplicates via composite-key hashing over a user-selected set of columns. | MVP |
| FR-101 | The application MUST detect fuzzy/near duplicates via normalized blocking + similarity scoring (token / Levenshtein / Jaro-Winkler) with a configurable threshold. | MVP |
| FR-102 | Duplicate output MUST be presented as duplicate **groups**, each with a representative row and a confidence score. | MVP |
| FR-103 | The user MUST be able to choose which columns participate in matching and adjust the fuzzy threshold, re-running detection. | MVP |
| FR-104 | The application MUST allow marking a group's keeper and flagging the rest for removal as fixable issues. | MVP |
| FR-105 | The application SHOULD provide a merge UI to combine field values across a duplicate group into the representative row. | v1.1 |
| FR-106 | Duplicate detection MUST honor memory bounds and cancellation on large datasets. | MVP |

**Acceptance criteria (selected):**
- **FR-100:** Two byte-identical rows on the key columns are grouped together; changing the key column set re-computes groups.
- **FR-101/102:** "John Smith" vs "Jon Smith" group at threshold 0.8 with a confidence score, and separate below it.

---

## 7. Schema Validation

See [`../03-engine/04-schema-validation.md`](../03-engine/04-schema-validation.md).

| ID | Statement | Priority |
|----|-----------|----------|
| FR-120 | The user MUST be able to define a `Schema` of columns with: name, type, required flag, and constraints (regex, numeric/date range, enum, unique, format). | MVP |
| FR-121 | The engine MUST validate the dataset against the active schema and emit typed `Issue`s (e.g., missing required column, type mismatch, constraint violation). | MVP |
| FR-122 | Schemas MUST be saveable and loadable as JSON files. | MVP |
| FR-123 | The application MUST be able to infer a draft schema from a data sample, which the user can edit before applying. | MVP |
| FR-124 | The application MUST detect and report column-order and column-name mismatches against the schema, with mapping support. | v1.1 |
| FR-125 | The application SHOULD support importing schemas from external definitions (e.g., JSON Schema subset) in a documented mapping. | Future |

**Acceptance criteria (selected):**
- **FR-121:** A column typed `integer, required` flags blank cells as required-missing and non-numeric cells as type-mismatch with distinct rule ids.
- **FR-123:** Inferring from a sample produces an editable schema whose applied validation matches a hand-written equivalent.

---

## 8. Health Score

See [`../03-engine/05-health-score.md`](../03-engine/05-health-score.md).

| ID | Statement | Priority |
|----|-----------|----------|
| FR-140 | The application MUST compute a single 0–100 **health score** for the dataset after validation. | MVP |
| FR-141 | The score MUST be a weighted aggregate across quality dimensions: Completeness, Validity, Uniqueness, Consistency, Accuracy, and (where applicable) Timeliness. | MVP |
| FR-142 | Per-rule outcome MUST be scored Passed=1 / Warning=0.5 / Failed=0, weighted by affected-row ratio and configurable dimension weights. | MVP |
| FR-143 | The application MUST present a per-dimension breakdown and allow drill-down from a dimension to the contributing issues. | MVP |
| FR-144 | The health score MUST update after fixes are applied to reflect the staged/committed state. | MVP |
| FR-145 | The application SHOULD allow the user to configure dimension weights, persisted in the profile. | v1.1 |
| FR-146 | The application MAY display health-score trend across re-validations within a session. | Future |

**Acceptance criteria (selected):**
- **FR-140/142:** A clean dataset scores 100; introducing N% failing cells lowers the score in a documented, reproducible way.
- **FR-143:** Clicking a dimension filters the issue explorer to that dimension's issues.

---

## 9. Fix Engine (Auto / Bulk)

See [`../03-engine/06-fix-engine.md`](../03-engine/06-fix-engine.md).

| ID | Statement | Priority |
|----|-----------|----------|
| FR-160 | The application MUST support **auto-fix** of a single issue using its paired fixer's suggested fix. | MVP |
| FR-161 | The application MUST support **bulk-fix**: applying one fix across all issues matching a rule (and optional filter), as a single transaction. | MVP |
| FR-162 | The application MUST provide "Fix All suggestions" that applies all auto-fixable issues, grouped per rule, each as an undoable transaction. | MVP |
| FR-163 | Every fix MUST be a reversible `FixCommand` capturing `old_value`, `new_value`, `label`, with `apply()` and `revert()`. | MVP |
| FR-164 | Fixes MUST apply to an in-memory **staging** layer; the user MUST explicitly **Apply** (commit) or **Discard**. | MVP |
| FR-165 | Before any bulk operation the application MUST show an affected-count confirmation. | MVP |
| FR-166 | The original source file MUST NEVER be mutated by a fix (reiterates FR-004). | MVP |
| FR-167 | The application MUST allow the user to manually edit a cell value as a fix, recorded as a `FixCommand`. | MVP |
| FR-168 | The application SHOULD support conditional/parameterized fixers (e.g., normalize date to ISO-8601, trim, change case, fill default). | MVP |
| FR-169 | The application SHOULD allow excluding specific issues from a bulk fix before commit. | v1.1 |

**Acceptance criteria (selected):**
- **FR-161/165:** Bulk-trimming whitespace across 10,000 cells shows "10,000 cells affected" before commit and applies as one undoable transaction.
- **FR-163/166:** After applying and reverting any fix, the in-memory dataset and the on-disk source are both unchanged from baseline.

---

## 10. Preview & Diff

See [`../03-engine/08-diff-engine.md`](../03-engine/08-diff-engine.md) and [`../05-ui-ux/06-diff-viewer-ui.md`](../05-ui-ux/06-diff-viewer-ui.md).

| ID | Statement | Priority |
|----|-----------|----------|
| FR-180 | Any fix or bulk operation MUST offer a **preview** showing the structured changeset (before/after) and the affected count before commit. | MVP |
| FR-181 | The application MUST provide a side-by-side before/after diff grid with changed cells highlighted, color-coded by fix type. | MVP |
| FR-182 | The diff MUST support cell-level, value-level, and row-level granularity with synced scrolling between panes. | MVP |
| FR-183 | The diff MUST be computed by a structured diff engine (changeset), not text diffing. | MVP |
| FR-184 | The user MUST be able to navigate between changes (next/previous change) in the diff viewer. | MVP |
| FR-185 | The diff colors MUST honor the colorblind-safe severity/fix palette from the design system ([`../05-ui-ux/02-design-system-and-theming.md`](../05-ui-ux/02-design-system-and-theming.md)). | MVP |

**Acceptance criteria (selected):**
- **FR-180:** Triggering a bulk fix opens a preview listing exactly the cells to change; cancelling makes no changes.
- **FR-182:** Scrolling the "before" pane scrolls "after" in lockstep; changed cells are visually distinct.

---

## 11. Undo / Redo

See [`../03-engine/07-undo-redo.md`](../03-engine/07-undo-redo.md).

| ID | Statement | Priority |
|----|-----------|----------|
| FR-200 | The application MUST support undo (`Ctrl+Z`) and redo (`Ctrl+Y`) of fix operations via the Command pattern with undo/redo stacks owned by `FixService`. | MVP |
| FR-201 | A bulk fix MUST undo/redo as a single transaction (one user action = one undo step). | MVP |
| FR-202 | The application MUST provide an **Action History** panel rendering the command stack with labels. | MVP |
| FR-203 | The user MUST be able to jump to any prior state via the Action History panel (jump-to-state). | MVP |
| FR-204 | Undo/redo state MUST stay consistent with the staging layer, health score, and diff view. | MVP |
| FR-205 | History MUST be linear in MVP; branching history is out of scope. | MVP |
| FR-206 | The applied-fix journal MUST be persisted with the session (see [Section 12](#12-session-management)) and restored on reopen. | MVP |

**Acceptance criteria (selected):**
- **FR-201:** Undo after a 10k-cell bulk fix reverts all 10k cells in one step; redo re-applies them in one step.
- **FR-203:** Selecting an earlier history entry restores the dataset to that exact state and updates the health score.

---

## 12. Session Management

See [`../02-architecture/09-session-management.md`](../02-architecture/09-session-management.md).

| ID | Statement | Priority |
|----|-----------|----------|
| FR-220 | A `Session` MUST capture: source reference, parse/import options, applied-fix journal, active schema, active profile, and view/filter state. | MVP |
| FR-221 | Sessions MUST be serializable to and loadable from disk (`Ctrl+S` to save). | MVP |
| FR-222 | The application MUST maintain a Recent Sessions list. | MVP |
| FR-223 | Re-opening a session MUST restore the dataset by re-importing the source with stored options and re-applying the fix journal deterministically. | MVP |
| FR-224 | The application MUST warn the user if the referenced source file is missing or has changed (hash/mtime mismatch) when reopening a session. | MVP |
| FR-225 | The application SHOULD support exporting/importing a session bundle for sharing (excluding raw source data unless explicitly included). | v1.1 |

**Acceptance criteria (selected):**
- **FR-223:** Saving a session after fixes, restarting, and reopening reproduces the identical dataset state, health score, and filters.
- **FR-224:** Reopening a session whose source moved shows a "source not found / relocate" prompt rather than crashing.

---

## 13. Crash Recovery

See [`../02-architecture/08-crash-recovery.md`](../02-architecture/08-crash-recovery.md).

| ID | Statement | Priority |
|----|-----------|----------|
| FR-240 | The application MUST autosave the session + applied-fix journal to the user-data dir periodically and on each committed transaction (write-ahead journaling). | MVP |
| FR-241 | Autosave writes MUST be atomic (temp file + rename) to avoid corrupt recovery files. | MVP |
| FR-242 | On restart after an abnormal exit, the application MUST detect the unclean shutdown and offer to restore the recovered session. | MVP |
| FR-243 | The user MUST be able to decline recovery and start fresh, with the recovery file retained until explicitly discarded or superseded. | MVP |
| FR-244 | Recovery MUST reconstruct state deterministically from the journal, consistent with [FR-223](#12-session-management). | MVP |
| FR-245 | The application SHOULD bound recovery-file size/retention (e.g., keep last N or rotate). | v1.1 |

**Acceptance criteria (selected):**
- **FR-242:** Force-killing the process mid-session, then relaunching, presents a restore prompt that recovers the last committed state.
- **FR-241:** Interrupting an autosave write never leaves a half-written recovery file that fails to load (verified via fault-injection test).

---

## 14. Export

See [`../03-engine/10-export-engine.md`](../03-engine/10-export-engine.md).

| ID | Statement | Priority |
|----|-----------|----------|
| FR-260 | The application MUST export the cleaned dataset to CSV, TSV, XLSX, JSON, JSON Lines, and XML (`Ctrl+E`). | MVP |
| FR-261 | Export MUST offer per-format options: delimiter, encoding (default UTF-8), quoting, sheet name, JSON shape (records/array/lines), and XML element/attribute mapping. | MVP |
| FR-262 | Export MUST stream output for large datasets within memory bounds. | MVP |
| FR-263 | Export MUST default to writing to a new file/location, never overwriting the source unless the user explicitly chooses to. | MVP |
| FR-264 | The application MUST support an optional **change-log export** summarizing all applied fixes. | MVP |
| FR-265 | The application MUST support saveable **export profiles** (format + options). | MVP |
| FR-266 | Export MUST run on a background worker with progress and cancellation. | MVP |
| FR-267 | The application SHOULD support exporting only selected/filtered rows or only changed rows. | v1.1 |
| FR-268 | The application SHOULD preserve reasonable round-trip fidelity per format as documented in [03-supported-formats.md](03-supported-formats.md). | MVP |

**Acceptance criteria (selected):**
- **FR-260/261:** Exporting to each format with chosen options produces a valid file re-importable by Import Doctor with matching row/column counts.
- **FR-264:** The change-log lists each applied fix with rule id, location, old→new value, and timestamp.

---

## 15. Plugins & SDK

See [`../04-plugins/01-plugin-architecture.md`](../04-plugins/01-plugin-architecture.md), [`../04-plugins/02-plugin-sdk.md`](../04-plugins/02-plugin-sdk.md), [`../04-plugins/03-plugin-lifecycle-and-security.md`](../04-plugins/03-plugin-lifecycle-and-security.md), and [ADR-003](../09-adr/ADR-003-plugin-entrypoints.md).

| ID | Statement | Priority |
|----|-----------|----------|
| FR-280 | Built-in rules, fixers, parsers, and exporters MUST self-register via a `@register` decorator into the `RuleRegistry` at import time. | MVP |
| FR-281 | The application MUST discover third-party plugins via `importlib.metadata` entry points: `importdoctor.rules`, `importdoctor.fixers`, `importdoctor.parsers`, `importdoctor.exporters`, `importdoctor.schemas`. | v1.1 |
| FR-282 | A versioned **Plugin SDK** MUST expose stable public interfaces, base classes, and a manifest schema (`plugin.toml`: id, name, version, api_version, entry points, permissions). | v1.1 |
| FR-283 | Plugin loading MUST follow the lifecycle: discover → validate manifest → check api_version compatibility → load → init → register → run → shutdown. | v1.1 |
| FR-284 | Plugin failures MUST be isolated: one bad plugin MUST NOT crash the application; the failure is logged and the plugin marked failed/disabled. | v1.1 |
| FR-285 | Plugins MUST declare filesystem/network permissions in the manifest; the core MUST block network by default, preserving the offline guarantee. | v1.1 |
| FR-286 | The application MUST provide a Plugins UI to list, enable/disable, and view status/permissions of installed plugins, persisted in configuration. | v1.1 |
| FR-287 | The SDK MUST enforce api_version compatibility and refuse to load plugins built against an incompatible major api_version. | v1.1 |

**Acceptance criteria (selected):**
- **FR-284:** A plugin that raises during init is reported as failed and the rest of the app runs normally.
- **FR-285/287:** A plugin requesting network without declared permission is denied; a plugin with mismatched major api_version is not loaded.

---

## 16. UI — Issue Explorer & Filters

See [`../05-ui-ux/01-ui-architecture.md`](../05-ui-ux/01-ui-architecture.md) and [`../05-ui-ux/03-screens-and-layouts.md`](../05-ui-ux/03-screens-and-layouts.md).

| ID | Statement | Priority |
|----|-----------|----------|
| FR-300 | The application MUST present an **Issue Explorer** listing all issues with rule id, severity, message, and location. | MVP |
| FR-301 | Selecting an issue MUST navigate/scroll the data grid to the affected cell/row and highlight it. | MVP |
| FR-302 | The user MUST be able to filter issues by severity, rule, column, and free-text search. | MVP |
| FR-303 | The user MUST be able to group issues (by rule, by column, by severity) and sort them. | MVP |
| FR-304 | The data grid MUST use row-window virtualization to remain responsive on large datasets (via `QAbstractItemModel`). | MVP |
| FR-305 | The data grid MUST visually flag cells with issues using the severity color tokens. | MVP |
| FR-306 | The user MUST be able to act on an issue directly from the explorer (apply fix, ignore/mute, manual edit). | MVP |
| FR-307 | The application MUST allow muting/ignoring an issue or a rule for the session, reflected in counts and health score handling. | v1.1 |
| FR-308 | The Issue Explorer MUST update incrementally as issue batches stream in during validation. | MVP |
| FR-309 | The application SHOULD support a column-statistics / profiling panel (null %, distinct count, min/max). | v1.1 |

**Acceptance criteria (selected):**
- **FR-301:** Clicking an issue scrolls a 1M-row grid to and highlights the exact cell without freezing.
- **FR-302/303:** Filtering to "ERROR + column = email" shows only matching issues; grouping by rule collapses correctly.

---

## 17. Theming & Dark Mode

See [`../05-ui-ux/02-design-system-and-theming.md`](../05-ui-ux/02-design-system-and-theming.md).

| ID | Statement | Priority |
|----|-----------|----------|
| FR-320 | The application MUST provide Light and Dark themes plus a "follow system" option. | MVP |
| FR-321 | Themes MUST be defined via a design-system token approach (color, spacing, typography scale) compiled to QSS. | MVP |
| FR-322 | The user MUST be able to switch theme at runtime without restart; the choice MUST persist. | MVP |
| FR-323 | Severity and fix-type colors MUST be colorblind-safe and consistent across grid, issue explorer, diff, and health score. | MVP |
| FR-324 | Themes MUST support a high-contrast variant for accessibility (see [`../05-ui-ux/05-accessibility.md`](../05-ui-ux/05-accessibility.md)). | v1.1 |

**Acceptance criteria (selected):**
- **FR-322:** Toggling Dark mode restyles the whole UI immediately and survives restart.
- **FR-320:** "Follow system" switches theme when the OS theme changes.

---

## 18. Keyboard Shortcuts & Command Palette

See [`../05-ui-ux/04-keyboard-shortcuts.md`](../05-ui-ux/04-keyboard-shortcuts.md).

| ID | Statement | Priority |
|----|-----------|----------|
| FR-340 | The application MUST be fully operable by keyboard, including a logical focus order across all panels. | MVP |
| FR-341 | The application MUST provide standard shortcuts: `Ctrl+O` open, `Ctrl+S` save session, `Ctrl+E` export, `Ctrl+Z`/`Ctrl+Y` undo/redo, `Ctrl+F` find, and F-keys for navigation. | MVP |
| FR-342 | The application MUST provide a **command palette** (`Ctrl+Shift+P`) exposing all commands with search. | MVP |
| FR-343 | Shortcuts MUST be remappable and persisted in configuration. | v1.1 |
| FR-344 | The command palette MUST show the bound shortcut next to each command. | MVP |
| FR-345 | The application MUST detect and warn on conflicting shortcut bindings when remapping. | v1.1 |

**Acceptance criteria (selected):**
- **FR-340:** A complete import→validate→fix→export workflow is achievable using only the keyboard.
- **FR-342/344:** The palette finds "Export" by fuzzy match and shows `Ctrl+E`.

---

## 19. Configuration

See [`../02-architecture/10-configuration.md`](../02-architecture/10-configuration.md).

| ID | Statement | Priority |
|----|-----------|----------|
| FR-360 | The application MUST persist configuration via a `QSettings`-backed `ConfigStore` with typed accessors. | MVP |
| FR-361 | Configuration MUST store at least: window geometry/layout, theme, recent files/sessions, last export settings, enabled plugins, and shortcut bindings. | MVP |
| FR-362 | The application MUST provide a Settings/Preferences screen to view and edit configuration. | MVP |
| FR-363 | The application MUST allow resetting configuration to defaults. | v1.1 |
| FR-364 | Configuration MUST have sensible defaults so the app is usable on first launch with no setup. | MVP |
| FR-365 | The auto-update check (the only optional network call) MUST be user-controllable and disablable via configuration (see [`../08-delivery/02-auto-update.md`](../08-delivery/02-auto-update.md)). | MVP |
| FR-366 | Licensing state (offline signed license) MUST be stored and validated locally (see [`../08-delivery/03-licensing.md`](../08-delivery/03-licensing.md)). | MVP |

**Acceptance criteria (selected):**
- **FR-360/361:** Changing theme and window layout persists across restarts.
- **FR-365:** Disabling auto-update results in zero outbound network calls (verified by network monitor in test).

---

## 20. Requirements Traceability Summary

| Capability area | FR range | Primary spec | Primary priority |
|-----------------|----------|--------------|------------------|
| Import | FR-001…011 | [09-session-management](../02-architecture/09-session-management.md) | MVP |
| Parsing & format detection | FR-020…028 | [09-parsers](../03-engine/09-parsers.md), [03-supported-formats](03-supported-formats.md) | MVP |
| Validation | FR-040…047 | [01-rule-engine](../03-engine/01-rule-engine.md) | MVP |
| Rule engine | FR-060…068 | [01-rule-engine](../03-engine/01-rule-engine.md) | MVP |
| Custom rules | FR-080…084 | [02-plugin-sdk](../04-plugins/02-plugin-sdk.md) | MVP/v1.1 |
| Duplicate detection | FR-100…106 | [03-duplicate-detection](../03-engine/03-duplicate-detection.md) | MVP |
| Schema validation | FR-120…125 | [04-schema-validation](../03-engine/04-schema-validation.md) | MVP |
| Health score | FR-140…146 | [05-health-score](../03-engine/05-health-score.md) | MVP |
| Fix engine | FR-160…169 | [06-fix-engine](../03-engine/06-fix-engine.md) | MVP |
| Preview & diff | FR-180…185 | [08-diff-engine](../03-engine/08-diff-engine.md) | MVP |
| Undo/redo | FR-200…206 | [07-undo-redo](../03-engine/07-undo-redo.md) | MVP |
| Session management | FR-220…225 | [09-session-management](../02-architecture/09-session-management.md) | MVP |
| Crash recovery | FR-240…245 | [08-crash-recovery](../02-architecture/08-crash-recovery.md) | MVP |
| Export | FR-260…268 | [10-export-engine](../03-engine/10-export-engine.md) | MVP |
| Plugins & SDK | FR-280…287 | [01-plugin-architecture](../04-plugins/01-plugin-architecture.md) | MVP/v1.1 |
| UI / issue explorer | FR-300…309 | [01-ui-architecture](../05-ui-ux/01-ui-architecture.md) | MVP |
| Theming / dark mode | FR-320…324 | [02-design-system-and-theming](../05-ui-ux/02-design-system-and-theming.md) | MVP |
| Shortcuts / palette | FR-340…345 | [04-keyboard-shortcuts](../05-ui-ux/04-keyboard-shortcuts.md) | MVP |
| Configuration | FR-360…366 | [10-configuration](../02-architecture/10-configuration.md) | MVP |

## Open Questions

- **OQ-FR-1:** Should multi-dataset (multi-tab) editing (FR-010) be promoted from Future to v1.1 given likely accountant workflows across linked sheets?
- **OQ-FR-2:** Exact default fuzzy-duplicate threshold and similarity metric default (FR-101) — to be fixed in [`../03-engine/03-duplicate-detection.md`](../03-engine/03-duplicate-detection.md).
- **OQ-FR-3:** Whether code-based custom rules (FR-082) ship in MVP behind the SDK or strictly v1.1.

## Future

- Watch-folder / scheduled re-import (FR-011).
- Branching undo history (beyond FR-205).
- External schema import beyond the documented subset (FR-125).
- Health-score trend history (FR-146).
