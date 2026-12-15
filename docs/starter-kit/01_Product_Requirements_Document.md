# Import Doctor — Product Requirements Document (PRD)

**Version:** 1.0 (MVP)
**Status:** Draft for build
**Last updated:** 2026-06-28
**Owner:** Vamsi Krishna Dasari

> Source basis: This PRD synthesizes the four deep-research reports in this project
> (UX research, customer analysis, persona/GTM, competitor landscape). Where a claim
> traces to research, it is grounded there rather than invented.

---

## 1. Problem Statement

Business users across HR, finance, recruiting, inventory, SAP/ERP, and data analysis
rely on spreadsheets as the intermediary for loading data into rigid systems
(Workday, QuickBooks, SAP, Shopify, ATS tools). **Importing that data fails constantly**
because of:

- Mismatched / missing headers
- Inconsistent date, number, and currency formats
- Duplicate rows (the single most common import failure)
- Encoding / hidden-character corruption (non-UTF-8, BOM, non-breaking spaces)
- Leading zeros stripped, numbers stored as text, scientific-notation mangling
- Cryptic, row-level "import failed" errors with no actionable explanation

Today users fix this **by hand in Excel**, repeatedly, losing hours per import. Existing
tools are either cloud-only and expensive (Flatfile, OneSchema), developer-only
(csvkit, SheetJS), or have dated/unguided UIs (OpenRefine, CSVed).

## 2. Product Vision

**An offline, fast, desktop tool that opens a messy CSV/Excel file, tells you in plain
English exactly what's wrong, fixes it safely with one click, and exports a clean file —
without sending your data to the cloud.**

The wedge vs. competitors (from competitor research): **offline-first + one-click repair
with transparent, plain-language explanations + safe undo.**

## 3. Goals & Non-Goals

### Goals (MVP)
- Import CSV and XLSX files (including large files, tens of thousands of rows)
- Detect data-quality issues deterministically (no AI in the core — see ADR-001)
- Auto-fix common issues safely, with a preview/diff before committing
- Full undo of any fix
- Export a clean file (CSV/XLSX) with chosen delimiter/encoding
- Run fully offline; no data leaves the machine

### Non-Goals (MVP — explicitly deferred)
- Duplicate-group merge UI (detection only; merge UI is v1.1)
- Data health-score dashboard (v1.1)
- Plugin marketplace / third-party plugins (architecture supports it; not shipped in MVP)
- AI-assisted fix suggestions (long-term; core stays deterministic)
- Cloud sync, collaboration, integrations (QuickBooks/SAP push) — future
- Direct database connectors

## 4. Target Users (MVP focus)

From customer research, prioritized by **pain × willingness-to-pay**:

| Priority | Persona | Why first |
|----------|---------|-----------|
| 1 | Accountants / finance | High pain, high WTP; date/number/currency errors |
| 2 | HR / payroll admins | Compliance pressure, encoding + required-field errors |
| 3 | Data analysts | Very high frequency; "80% of time is cleaning" |
| 4 | SAP/ERP consultants | Highest WTP, but enterprise sales cycle — design for, sell later |

MVP UI and default rules should make an **accountant or HR admin** successful in
their first session without reading a manual.

## 5. Core User Flow (MVP)

```
Launch → Drop/select file → Parse + validate (background, progress shown)
  → Issue list + sample preview
  → Select issue OR bulk action → Preview diff (before/after)
  → Apply fix (undoable) → repeat
  → Export clean file (format/delimiter/encoding) → Done
```

(Detailed flowchart in UX research report, "Proposed User Flow".)

## 6. Functional Requirements

### 6.1 Import
- FR-1: Accept `.csv`, `.tsv`, `.xlsx`, `.xls` via drag-drop or file dialog.
- FR-2: Auto-detect delimiter, encoding, and header row; let user override.
- FR-3: Parse in a background worker thread; UI never freezes.
- FR-4: Show a sample (first ~100 rows) immediately while full file parses.
- FR-5: For XLSX, let user choose the sheet.

### 6.2 Validation (deterministic rule engine)
- FR-6: Run a library of validation rules over the dataset, streamed/chunked.
- FR-7: Each issue has: severity (error/warning), rule id, plain-language
  description, row, column, and (if fixable) a proposed fix.
- FR-8: MVP rule set (highest-impact from research):
  - Trim leading/trailing whitespace
  - Normalize encoding / strip non-printable + BOM + non-breaking spaces
  - Inconsistent date format → normalize to chosen target (e.g. ISO `YYYY-MM-DD`)
  - Number/currency cleanup (strip `$`, `,`, currency symbols; fix decimal separator)
  - Leading-zero / text-vs-number preservation (don't lose `00123`)
  - Missing required field (user marks columns as required)
  - Duplicate row / duplicate key **detection** (flag only in MVP)
  - Empty rows / empty columns
  - Email format validation
  - Inconsistent casing (optional fix: Title Case / UPPER)
- FR-9: Validation must be streamable so results append to the list incrementally.

### 6.3 Issue exploration
- FR-10: Virtualized table of issues (handle thousands of rows smoothly via
  `QAbstractItemModel` + `QTableView`).
- FR-11: Filter by severity, rule type, column; text search (Ctrl+F).
- FR-12: Sort by any column; default sort by severity then row.
- FR-13: Active-filter chips, removable.

### 6.4 Fix & preview
- FR-14: Side-by-side before/after diff for a selected issue or bulk selection.
- FR-15: Bulk actions ("Trim whitespace in all cells", "Normalize all dates")
  show a confirmation with affected-count before applying.
- FR-16: Fixes apply to an in-memory staging copy; explicit Apply vs Discard.
- FR-17: All fixes are **undoable** (Ctrl+Z / Ctrl+Y), with an action-history pane.

### 6.5 Export
- FR-18: Export dialog: format (CSV/XLSX), delimiter, encoding (default UTF-8),
  sheet name. Show preview of first rows.
- FR-19: Optionally export a change-log (summary of edits made).
- FR-20: Remember last-used export settings between sessions.

## 7. Non-Functional Requirements

- NFR-1: **Offline only.** No network calls in the core path. (Privacy is a selling point.)
- NFR-2: **Performance.** Open + validate a 100k-row / ~50MB file without freezing;
  UI stays responsive via worker threads + virtualization + chunked validation.
- NFR-3: **Deterministic.** Same input → same issues/fixes (ADR-001, no AI in core).
- NFR-4: **Safe.** Never mutate the user's original file; always work on a copy.
- NFR-5: **Cross-platform target:** Windows first (primary user base), then macOS.
- NFR-6: **Extensible.** Validation rules and fixes are plugins behind interfaces.

## 8. Success Metrics (post-launch)

- Time-to-first-clean-export (target < 3 min for a typical dirty file)
- % of detected issues that user accepts the auto-fix for
- Files processed per user per week (retention proxy)
- Trial → paid conversion, segmented by persona email domain

## 9. Pricing (directional, not MVP-blocking)

From competitor research: undercut SaaS with a **one-time license + free trial**
(reference point: TablePlus $99 perpetual). Validate later; not required to build MVP.

## 10. Release Plan

- **MVP (v1.0):** Sections 6.1–6.5 above, Windows.
- **v1.1:** Duplicate merge UI, data-health-score dashboard, import profiles/templates.
- **v1.2:** Third-party plugin SDK public, macOS, persona templates.
- **Later:** Optional AI explanations (out of core), integrations.

## 11. Open Questions

- Target date format default per locale — auto-detect vs ask once?
- How are "required columns" specified — inferred from target template, or user-tagged?
- Free-trial mechanism (time-limited vs row-limited)?

## 12. Compliance / Legal Note (non-product)

Per the employment-handbook review done earlier: build on **personal GitHub + personal
email**, no company code/data, unrelated to employer's projects. The Claude Code account
tied to a company email is the open risk — prefer a personal account for this project.
Move to a personal laptop when feasible. (Tracked outside this PRD.)
