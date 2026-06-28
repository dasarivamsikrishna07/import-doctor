# Product Requirements Document

**Document:** 00-overview/04-product-requirements-document.md
**Status:** Draft v1.0
**Last updated:** 2026-06-28
**Related:** [Product Vision](01-product-vision.md) · [Glossary](02-glossary.md) · [Personas & Use Cases](03-personas-and-use-cases.md) · [Functional Requirements](../01-requirements/01-functional-requirements.md) · [Non-Functional Requirements](../01-requirements/02-non-functional-requirements.md) · [Supported Formats](../01-requirements/03-supported-formats.md) · [Release Roadmap](../08-delivery/04-release-roadmap.md) · [Licensing](../08-delivery/03-licensing.md) · [ADR-001 No AI in Core](../09-adr/ADR-001-no-ai-in-core.md)

## Purpose

This Product Requirements Document (PRD) defines the **what**, **why**, and **who** of Import Doctor at the product level: the problem, the target customers and their willingness to pay, the value proposition and differentiation, the scope across all four supported file families, the phased release plan, and the commercial strategy. It is the canonical product-level reference for the engineering, design, and go-to-market teams. Detailed, testable requirements live in the [Functional](../01-requirements/01-functional-requirements.md) and [Non-Functional Requirements](../01-requirements/02-non-functional-requirements.md) documents; this PRD references rather than restates them.

---

## Table of Contents

1. [Problem Statement](#1-problem-statement)
2. [Goals & Non-Goals](#2-goals--non-goals)
3. [Target Users & Segments](#3-target-users--segments)
4. [Value Proposition & Differentiation](#4-value-proposition--differentiation)
5. [Scope](#5-scope)
6. [User Flows](#6-user-flows)
7. [Feature Breakdown by Capability Area & Release Phase](#7-feature-breakdown-by-capability-area--release-phase)
8. [Success Metrics & KPIs](#8-success-metrics--kpis)
9. [Pricing & Packaging Strategy](#9-pricing--packaging-strategy)
10. [Assumptions](#10-assumptions)
11. [Constraints](#11-constraints)
12. [Dependencies](#12-dependencies)
13. [Risks & Mitigations](#13-risks--mitigations)
14. [Open Questions](#14-open-questions)

---

## 1. Problem Statement

Across finance, HR, recruiting, analytics, inventory, and enterprise ERP work, the spreadsheet is the universal intermediary for moving data into rigid downstream systems — QuickBooks, Xero, Sage, NetSuite, Workday, BambooHR, ADP, SuccessFactors, SAP S/4HANA, Greenhouse, Shopify, and hundreds more. The hand-off almost never works the first time. Imports fail, or worse, silently corrupt data, because of a recurring set of structural and content defects:

- **Mismatched, missing, or duplicated headers** and columns that don't line up with the target template.
- **Inconsistent date, number, and currency formats** (MM/DD/YYYY vs DD/MM/YYYY, comma decimal separators, `$`/`€` symbols, numbers stored as text).
- **Duplicate rows and duplicate keys** — the single most common cause of rejected bulk loads.
- **Encoding and hidden-character corruption** — non-UTF-8 bytes, BOM markers, non-breaking spaces, mojibake from copy-paste, accented names mangled in transit.
- **Lost data fidelity** — stripped leading zeros (`00123` → `123`), long IDs flipped to scientific notation, formula cells exported instead of values.
- **Missing required fields** that block an entire record (or an entire load of thousands of rows).
- **Structural traps** — merged cells, multiple tables per sheet, blank rows/columns, multi-line cells, embedded sub-headers.
- **Cryptic, row-level "import failed" errors** from the destination system that name a row number but not an actionable cause.

Today, users fix this **by hand in Excel**, on every import, losing hours per cycle. The research is consistent across segments: analysts report spending 60–80% of project time on data prep; accountants cite documented multi-million-dollar losses from a single copy-paste error; SAP cutovers stall for days because one stray character halts a 10,000-row load; HR onboarding is delayed by encoding errors discovered only at payroll time.

Existing tooling forces an unappealing trade-off:

| Category | Examples | Why it falls short |
|----------|----------|--------------------|
| Cloud onboarding/import SaaS | Flatfile, OneSchema, CSVBox | Per-seat/usage subscription cost; **requires uploading sensitive data to the cloud** — a non-starter for finance, HR, and ERP teams under privacy/compliance constraints. |
| Developer libraries | csvkit, pandas, SheetJS | Code-only; inaccessible to accountants, HR, recruiters, inventory managers. |
| Legacy desktop utilities | OpenRefine, CSVed, Excel itself | Dated/unguided UX, steep learning curve, no plain-language explanations, no safe one-click repair, weak large-file handling. |
| ERP-native loaders | SAP LSMW/Migration Cockpit, HRIS import wizards | Rigid, cryptic logs, no pre-flight repair; they *report* failure rather than help *prevent* it. |

**The gap:** there is no fast, guided, **offline** desktop application that opens a messy file in any common format, explains in plain English exactly what is wrong, repairs it safely with one click and full undo, and exports a clean file — without the data ever leaving the machine.

## 2. Goals & Non-Goals

### Product Goals (full commercial scope)

| # | Goal |
|---|------|
| G1 | Import **all four supported file families** — CSV/TSV, Excel (XLSX and legacy XLS), JSON (incl. JSON Lines), and XML — including large files (target: 1M rows / ~500MB) without freezing the UI. |
| G2 | Detect data-quality issues **deterministically** with a transparent, configurable rule engine — same input always yields the same issues (no AI in the core; see [ADR-001](../09-adr/ADR-001-no-ai-in-core.md)). |
| G3 | Explain every issue in **plain, non-technical language** with precise location and a concrete suggested fix. |
| G4 | Repair issues **safely** — auto-fix, bulk-fix, and "Fix All," each previewed via a before/after diff, applied to a staging layer, fully undoable, never mutating the original file. |
| G5 | Validate against **user-defined or inferred schemas**; detect **exact and fuzzy duplicates**; compute a **health score** with a per-dimension breakdown. |
| G6 | Export clean output to **CSV/TSV/XLSX/JSON/XML** with full control over delimiter, encoding, shape, and an optional change-log. |
| G7 | Run **fully offline** by default — no telemetry, no data egress; the only optional network call is a user-disablable update check. |
| G8 | Be **extensible** via a versioned Plugin SDK so rules, fixers, parsers, exporters, and schemas can be added by third parties. |
| G9 | Ship as a **signed, installable cross-platform desktop app** (Windows, macOS, Linux) sold under a perpetual license with a free trial. |
| G10 | Let a non-technical user (accountant or HR admin) reach a clean export in their first session **without reading a manual**. |

### Non-Goals

| # | Non-Goal | Rationale |
|---|----------|-----------|
| NG1 | Cloud storage, sync, or multi-user collaboration | Offline/privacy is the core wedge; conflicts with the value proposition. |
| NG2 | Direct live connectors that push into QuickBooks/SAP/Workday/Shopify | File-based clean export is the wedge; integrations are a Future-phase plugin opportunity. |
| NG3 | Direct database (SQL) source/sink connectors | Out of scope for the file-centric product; potential future plugin. |
| NG4 | AI/LLM-driven fix generation in the core engine | Determinism is a guarantee. Any AI capability must be an optional, out-of-core plugin that never gates the core path ([ADR-001](../09-adr/ADR-001-no-ai-in-core.md)). |
| NG5 | A general-purpose spreadsheet editor / pivot/charting tool | Import Doctor is a data-quality and repair tool, not a replacement for Excel. |
| NG6 | A hosted plugin marketplace with payments | The SDK and entry-point discovery are in scope; a commercial marketplace is Future. |
| NG7 | Mobile or web/browser clients | Desktop-only by design. |

## 3. Target Users & Segments

Segments are prioritized by **pain × willingness-to-pay (WTP) × import frequency**, synthesized from the customer and persona research. Detailed persona narratives live in [03-personas-and-use-cases.md](03-personas-and-use-cases.md).

### 3.1 Segment priority & willingness to pay

| Priority | Segment | Pain severity | Import frequency | WTP | Tech skill | Notes |
|:--------:|---------|:-------------:|:----------------:|:---:|:----------:|-------|
| 1 | **Accountants / Finance teams** | High | Monthly/quarterly + year-end | Medium-High | Medium | Audit/compliance pressure; date/number/currency errors; documented high cost of mistakes. Strong default-persona for MVP UX. |
| 2 | **HR / Payroll admins** | High | Weekly/monthly | Medium | Medium | Rigid HRIS templates, required-field and encoding errors, compliance sensitivity. |
| 3 | **Data analysts** | High | Very frequent (per project) | Medium-High | High | "80% of time is cleaning"; value automation, large-file handling, diff/audit trail, JSON/XML support. |
| 4 | **SAP / ERP consultants** | Very High | Project/cutover (infrequent, large) | **Highest** | High | Highest budgets; mission-critical, large-volume loads; long enterprise sales cycle — design for, monetize via Pro/Enterprise. |
| 5 | **Inventory / operations managers** | High | Daily/periodic | Medium | Medium | Duplicate SKUs, unit mismatches, leading-zero UPCs, version drift. |
| 6 | **Recruiters / talent acquisition** | Medium | Weekly/on-demand | Low-Medium | Low-Medium | Duplicate emails, multi-value cells, name/phone normalization. |
| 7 | **QA engineers / testers** | Medium | Project-based | Low-Medium | Medium | CSV syntax validity, schema conformance for test data; rarely the buyer. |
| 8 | **Small-business owners** | Medium-High | Sporadic | **Lowest** | Low | High relative pain, tight budgets; value a one-time, simple purchase. |

**Buyer vs. user.** In segments 1–5 the decision-maker often differs from the daily user (e.g., a finance controller buys for the AP clerk; an ERP practice lead buys for a migration team). Packaging (per-seat Pro, site/Enterprise) must accommodate this. In segments 6–8 the user is usually the buyer and is highly price-sensitive — addressed by the entry tier and a generous trial.

### 3.2 Primary vs. secondary targets

- **Primary (MVP/v1.x design center):** Accountants, HR/payroll admins, data analysts. The default rule set, plain-language copy, and onboarding are tuned for a non-technical finance/HR user succeeding unaided.
- **Secondary (explicitly designed-for, monetized via higher tiers and later phases):** SAP/ERP consultants, inventory managers, recruiters, QA, small-business owners.

## 4. Value Proposition & Differentiation

> **Open a messy CSV, Excel, JSON, or XML file; see in plain English exactly what's wrong; fix it safely with one click and full undo; export a clean file — and your data never leaves your machine.**

Three pillars define the wedge and the brand:

1. **Offline & private by default.** No upload, no telemetry, no account required to run. The validation/repair engine makes zero network calls; the only optional network call is a user-disablable signed update check ([Security & Privacy](../02-architecture/11-security-and-privacy.md), [Auto-Update](../08-delivery/02-auto-update.md)). This directly unlocks the highest-WTP, most privacy-constrained buyers (finance, HR, ERP) that cloud SaaS cannot serve.
2. **Deterministic & transparent.** Every issue and every fix is rule-driven and reproducible — same input, same output ([ADR-001](../09-adr/ADR-001-no-ai-in-core.md)). Plain-language explanations replace cryptic codes. This builds the trust that finance/audit and enterprise migration users require, and makes results defensible and auditable.
3. **One-click, safe repair.** Auto-fix, bulk-fix, and "Fix All" — each previewed via a before/after diff with an affected-row count, applied to a staging layer, fully reversible, with the original file never mutated. Safety is what lets non-technical users act with confidence.

### 4.1 Differentiation matrix

| Capability | Import Doctor | Cloud import SaaS (Flatfile/OneSchema) | Dev libraries (pandas/csvkit) | Legacy desktop (OpenRefine/Excel) |
|------------|:------------:|:--------------------------------------:|:-----------------------------:|:---------------------------------:|
| Runs fully offline / on-prem | ✅ | ❌ | ✅ | ✅ |
| No data egress / privacy guarantee | ✅ | ❌ | ✅ | ✅ |
| Plain-language issue explanations | ✅ | partial | ❌ | ❌ |
| One-click safe repair + preview diff | ✅ | partial | ❌ | partial |
| Full undo / action history | ✅ | partial | ❌ | partial |
| Deterministic (no hidden AI) | ✅ | varies | ✅ | ✅ |
| No-code, guided UX | ✅ | ✅ | ❌ | partial |
| All four formats (CSV/XLSX/XLS/JSON/XML) | ✅ | partial | ✅ | partial |
| Large-file (1M rows) handling | ✅ | varies | ✅ | ❌ |
| One-time perpetual license | ✅ | ❌ (subscription) | n/a | varies |
| Extensible via plugin SDK | ✅ | ❌ | n/a | partial |

## 5. Scope

### 5.1 Supported formats (all four families — full commercial scope)

| Family | Read | Write | Key handling | Library (locked) |
|--------|:----:|:-----:|--------------|------------------|
| CSV / TSV | ✅ | ✅ | Charset detection, dialect/delimiter sniffing, streaming chunked read | pandas + pyarrow; `charset-normalizer` |
| Excel XLSX | ✅ | ✅ | Read-only/write-only streaming for large files; sheet selection | `openpyxl` |
| Excel XLS (legacy) | ✅ | (export to XLSX) | Legacy binary read | `xlrd` |
| JSON / JSON Lines | ✅ | ✅ | Streaming over arrays of records; configurable shape on export | `ijson` |
| XML | ✅ | ✅ | Streaming `iterparse`; element/attribute mapping | `lxml.etree.iterparse` |

See [Supported Formats](../01-requirements/03-supported-formats.md) and [Parsers](../03-engine/09-parsers.md) for the full per-format detail, edge cases, and the `Parser` port contract.

### 5.2 Core capability areas (in scope)

All capabilities are part of the full commercial product; the [release phasing](#7-feature-breakdown-by-capability-area--release-phase) in §7 sequences their delivery.

- **Import & parsing** — drag-drop/dialog, format/encoding/delimiter/header detection with override, sheet selection, background streaming parse, instant sample preview.
- **Validation rule engine** — independent, declarative, configurable rules (cell/column/row/cross-row/dataset level), streamed in batches ([Rule Engine](../03-engine/01-rule-engine.md), [Rules Catalog](../03-engine/02-validation-rules-catalog.md)).
- **Issue exploration** — virtualized issue table, filter/sort/search, severity chips, drill-down to source cells.
- **Fix engine** — auto-fix, bulk-fix, "Fix All," staging layer, preview, affected-count confirmation ([Fix Engine](../03-engine/06-fix-engine.md)).
- **Undo/redo & action history** — command pattern, transactional bulk ops, jump-to-state ([Undo/Redo](../03-engine/07-undo-redo.md)).
- **Diff viewer** — structured side-by-side before/after with color-coded changes ([Diff Engine](../03-engine/08-diff-engine.md), [Diff Viewer UI](../05-ui-ux/06-diff-viewer-ui.md)).
- **Duplicate detection** — exact (composite-key hash) + fuzzy (blocking + similarity); grouping with representative row & confidence; merge UI ([Duplicate Detection](../03-engine/03-duplicate-detection.md)).
- **Schema validation** — define/import/infer schemas; typed constraint validation ([Schema Validation](../03-engine/04-schema-validation.md)).
- **Health score** — weighted multi-dimension 0–100 score with breakdown ([Health Score](../03-engine/05-health-score.md)).
- **Export engine** — all formats with options + optional change-log + export profiles ([Export Engine](../03-engine/10-export-engine.md)).
- **Sessions & crash recovery** — serializable sessions, recent list, write-ahead autosave/restore ([Session Management](../02-architecture/09-session-management.md), [Crash Recovery](../02-architecture/08-crash-recovery.md)).
- **Profiles** — saved rule/option sets and persona templates.
- **Plugin system** — entry-point discovery, versioned SDK, sandboxed lifecycle ([Plugin Architecture](../04-plugins/01-plugin-architecture.md), [Plugin SDK](../04-plugins/02-plugin-sdk.md)).
- **UX foundation** — theming/dark mode, keyboard operability + command palette, accessibility ([Design System](../05-ui-ux/02-design-system-and-theming.md), [Shortcuts](../05-ui-ux/04-keyboard-shortcuts.md), [Accessibility](../05-ui-ux/05-accessibility.md)).
- **Delivery** — packaging/signing, offline licensing, opt-in auto-update ([Packaging](../08-delivery/01-packaging-and-distribution.md), [Licensing](../08-delivery/03-licensing.md)).

### 5.3 Out of scope

As enumerated in the [Non-Goals](#2-goals--non-goals) (NG1–NG7).

## 6. User Flows

### 6.1 Primary flow — open, repair, export

```
Launch ─► Drop/select file ─► Auto-detect format, encoding, delimiter, header
                                    │  (user may override; choose sheet for Excel)
                                    ▼
        Background streaming parse (progress shown) ─► Sample preview (~first 100 rows) renders immediately
                                    │
                                    ▼
        Validation runs on worker threads, issues stream into the list in batches
                                    │
                                    ▼
        Issue list + data grid ─► Filter / sort / search / select issue or bulk group
                                    │
                          ┌─────────┴───────────────┐
                          ▼                          ▼
                 Single auto-fix            Bulk-fix / "Fix All"
                          │                          │ (affected-count confirmation)
                          └────────────┬─────────────┘
                                       ▼
                          Preview diff (before/after, affected count)
                                       ▼
                          Apply to staging (undoable)  ◄── repeat across issues
                                       ▼
                 Review health score ─► Export dialog (format / delimiter / encoding / shape / sheet)
                                       ▼
                 Optional change-log export ─► Clean file written (original untouched) ─► Done
```

### 6.2 Schema-driven validation flow

```
Open file ─► Define schema (manual) OR import schema (JSON) OR infer draft from sample
        ─► Map file columns to schema fields ─► Validate against constraints
        (type / required / regex / range / enum / unique / format)
        ─► Typed issues appear in issue list ─► repair via standard fix flow ─► export
        ─► Optionally save schema + mapping as a reusable Profile
```

### 6.3 Duplicate detection & merge flow

```
Select key columns ─► Run exact (composite-key hash) and/or fuzzy (blocking + similarity, threshold)
        ─► Duplicate groups listed (representative row + confidence per group)
        ─► [Detection only in MVP] ─► [v1.1+: choose survivor, merge, or delete duplicates]
        ─► changes staged, previewed, undoable ─► export
```

### 6.4 Session resume / crash recovery flow

```
Restart after normal exit ─► "Recent sessions" offered ─► reopen (source ref + parse opts + fix journal + schema + view state restored)
Restart after abnormal exit ─► autosave journal detected ─► "Restore unsaved work?" ─► state rebuilt from write-ahead journal
```

### 6.5 First-run / onboarding flow

```
First launch ─► trial activated (no account required) ─► optional sample dataset offered
        ─► guided first import with inline tips ─► success state: clean export achieved unaided
```

## 7. Feature Breakdown by Capability Area & Release Phase

Phases: **MVP (v1.0)**, **v1.1**, **v1.2**, **Future**. This sequencing aligns with the [Release Roadmap](../08-delivery/04-release-roadmap.md). Individual line items map to specific FRs in [Functional Requirements](../01-requirements/01-functional-requirements.md).

| Capability area | MVP (v1.0) | v1.1 | v1.2 | Future |
|-----------------|-----------|------|------|--------|
| **Formats** | CSV/TSV, XLSX, XLS (read); export CSV/TSV/XLSX | JSON (read/write incl. JSON Lines) | XML (read/write); XLS-specific edge hardening | Fixed-width, Parquet, Google Sheets export (plugins) |
| **Import & parsing** | Drag-drop/dialog; encoding/delimiter/header detection + override; sheet selection; streaming parse; instant sample | Multi-sheet handling; saved parse options per source | Schema-on-import mapping templates | Live source connectors (plugin) |
| **Rule engine** | Core deterministic engine; streamed batches; per-session enable/disable | Rule parameter profiles | Rule packs by persona | Community rule packs via marketplace |
| **Validation rules** | High-impact set: whitespace trim, encoding/BOM/non-printable normalize, date normalization, number/currency cleanup, leading-zero/text-vs-number preservation, required-field, empty rows/cols, email format, casing, duplicate **detection** | Phone normalization, range/enum checks, cross-column consistency | Locale-aware date/number packs; XML/JSON structural rules | AI-assisted *suggestions* (out-of-core plugin) |
| **Issue exploration** | Virtualized table; filter by severity/rule/column; search; sort; chips | Saved filter views | Grouped issue navigation | — |
| **Fix engine** | Auto-fix, bulk-fix, Fix All; staging; preview; affected-count confirm; original never mutated | — | Conditional/parameterized bulk fixes | — |
| **Undo/redo** | Linear undo/redo; transactional bulk ops; action history panel | Jump-to-state | — | — |
| **Diff viewer** | Side-by-side before/after; color-coded changed cells; synced scroll | Row- and value-level diff modes | — | — |
| **Duplicate detection** | Exact + fuzzy detection; grouping + confidence | **Merge UI** (survivorship, merge/delete) | Configurable blocking strategies | — |
| **Schema validation** | — | Define/import schema; type/required/regex/range/enum/unique/format checks; save/load (JSON) | **Schema inference** from sample; mapping templates | Schema library sharing |
| **Health score** | — | Weighted 0–100 score + per-dimension breakdown + drill-down | Configurable dimension weights | Trend tracking across runs |
| **Export engine** | CSV/TSV/XLSX with options; remember last settings | JSON export; optional change-log export | XML export; export profiles | Templated/destination-shaped exports |
| **Sessions & recovery** | Session save/load; recent list; write-ahead autosave + restore | — | — | — |
| **Profiles / templates** | — | User-saved rule/option profiles | Built-in persona templates (HR, Invoice, Inventory, Candidate) | Importable shared profiles |
| **Plugin system** | Internal architecture (built-in self-registration); offline guarantee enforced | — | **Public Plugin SDK**; entry-point discovery; sandboxed lifecycle; example plugins | Plugin marketplace |
| **UX foundation** | Light/Dark/system theme; core shortcuts; baseline accessibility | Command palette (Ctrl+Shift+P); remappable shortcuts | High-contrast, full screen-reader, scalable UI | — |
| **Platforms** | Windows (signed installer) | macOS (notarized DMG) | Linux (AppImage) | — |
| **Delivery** | Offline license keys; free trial; opt-in signed auto-update | — | Tiered licensing enforcement (Free/Pro/Enterprise) | Volume/site licensing portal |

> **MVP success center:** the MVP delivers the full open → validate → repair (preview/undo) → export loop for CSV/XLSX/XLS on Windows, tuned so an accountant or HR admin succeeds unaided. JSON, XML, schema validation, health score, and duplicate merge are deliberately sequenced into v1.1/v1.2 to protect MVP focus while the architecture supports them from day one.

## 8. Success Metrics & KPIs

### 8.1 Activation & value delivery

| Metric | Definition | Target |
|--------|------------|--------|
| Time-to-first-clean-export | Median elapsed time from file open to first successful clean export | < 3 min for a typical dirty file |
| First-issue latency | Time from open to first issues visible | < 2 s (perf NFR) |
| First-session success rate | % of first-time users who reach a clean export unaided | ≥ 70% |
| Auto-fix acceptance rate | % of detected, fixable issues for which the user applies the suggested fix | ≥ 60% |

### 8.2 Engagement & retention

| Metric | Definition | Target |
|--------|------------|--------|
| Files processed / active user / week | Usage frequency (retention proxy) | Trend upward; ≥ 3 for primary segments |
| Week-4 retention | % of activated users still active at week 4 | ≥ 40% |
| Feature adoption | % of sessions using duplicate detection / schema / health score (post-v1.1) | Track per feature |
| Most-used validators | Ranking of triggered rules | Informs rule roadmap |

### 8.3 Commercial

| Metric | Definition | Target |
|--------|------------|--------|
| Trial → paid conversion | % of trials converting, segmented by persona (email domain) | ≥ 5% overall; higher for finance/HR/ERP |
| ARPU by segment | Avg revenue per paying user, by tier/persona | Track; ERP/finance highest |
| Refund/chargeback rate | Post-purchase dissatisfaction proxy | < 3% |
| Tier mix | Distribution across Free trial / Pro / Enterprise | Monitor upgrade path health |

### 8.4 Quality & trust

| Metric | Definition | Target |
|--------|------------|--------|
| Determinism regression rate | Golden-file test failures (dirty→clean) per release | 0 in release builds |
| Crash-free sessions | % of sessions with no abnormal exit | ≥ 99.5% |
| Data-loss incidents | Reports of original-file mutation or unrecoverable loss | 0 (hard guarantee) |
| Large-file performance | 1M-row/~500MB open+validate without freeze | Met in CI benchmarks |

> Privacy posture: all product analytics are **opt-in and local-first**; no silent telemetry. Conversion/segment metrics are derived from license activations and voluntary surveys, consistent with the offline guarantee ([Security & Privacy](../02-architecture/11-security-and-privacy.md)).

## 9. Pricing & Packaging Strategy

### 9.1 Model

A **one-time perpetual license + time-limited free trial**, deliberately positioned against subscription cloud SaaS. This matches the strong segment preference for a simple, ownable purchase (especially SMB and individual professionals) while removing the privacy objection that blocks cloud tools in finance/HR/ERP. Licensing is enforced **offline** via signed, locally-validated license files — no phone-home required ([Licensing](../08-delivery/03-licensing.md)).

### 9.2 Tiers

| Tier | Audience | Capabilities (directional) | Price (directional) |
|------|----------|---------------------------|---------------------|
| **Free Trial** | Evaluators | Full feature set, time-limited (e.g., 14 days); watermark/change-log on export optional | $0 |
| **Pro** | Individual professionals & small teams (accountants, analysts, HR admins, recruiters, inventory) | All formats, all core capabilities, schema validation, health score, duplicate merge, profiles, single-user perpetual license + 1 year of updates | One-time, value-anchored near established perpetual desktop tools (reference point: TablePlus ~$99) |
| **Enterprise** | ERP/SAP consultancies, finance/HR departments | Pro + volume/site licensing, priority support, plugin SDK entitlements, advanced/large-file & enterprise schema features, extended update term | Custom / per-seat or site |

### 9.3 Packaging principles

- **Perpetual core, paid major upgrades.** A purchase includes the bought version plus a defined window of updates; major version upgrades are paid — sustainable without subscriptions.
- **Trial mechanism: time-limited** (preferred over row-limited so users can validate on real, full-size files — the moment of value). Final choice tracked in [Open Questions](#14-open-questions).
- **Generous, frictionless trial** — no account required to start, consistent with offline/privacy positioning; activation only at purchase.
- **Segment-tailored go-to-market**, not segment-locked features: messaging and sample datasets per persona (HR, finance, inventory, recruiting, analytics, SAP) drive the same product into different communities (see persona channels in [03-personas-and-use-cases.md](03-personas-and-use-cases.md)).
- **Enterprise as a designed-for, sales-led motion** layered on the same binary via licensing tier — no separate codebase.

## 10. Assumptions

| # | Assumption |
|---|------------|
| A1 | Target users will continue to rely on file-based hand-off (CSV/Excel/JSON/XML) into rigid systems for the foreseeable future. |
| A2 | Privacy/offline operation is a decisive purchase driver for the highest-WTP segments (finance, HR, ERP), not merely a nice-to-have. |
| A3 | A one-time perpetual price will outconvert subscriptions for the price-sensitive long tail while remaining viable for enterprise via tiering. |
| A4 | The locked deterministic rule set covers the large majority of real-world import defects without AI. |
| A5 | Windows is the dominant platform for the primary segments, justifying Windows-first delivery. |
| A6 | Non-technical users can succeed unaided given plain-language explanations, safe defaults, and preview/undo. |
| A7 | Large-file performance targets (1M rows/~500MB) are achievable on commodity hardware via streaming + Arrow-backed storage. |

## 11. Constraints

| # | Constraint | Source |
|---|-----------|--------|
| C1 | **No AI in the core engine**; deterministic only. | [ADR-001](../09-adr/ADR-001-no-ai-in-core.md) |
| C2 | **No network in the core path**; offline guarantee; only opt-in update check. | Brief / [Security & Privacy](../02-architecture/11-security-and-privacy.md) |
| C3 | **Original source file is never mutated**; all work on a staging copy. | Brief / Fix engine |
| C4 | Python 3.12+, PySide6 (Qt Widgets), hexagonal architecture; `domain/` imports nothing heavy. | Brief / [Architecture Overview](../02-architecture/01-architecture-overview.md) |
| C5 | Locked parsing libraries per format (pandas+pyarrow, openpyxl, xlrd, ijson, lxml). | [ADR-004](../09-adr/ADR-004-parsing-libraries.md) |
| C6 | Qt UI on main thread only; all heavy work on QThread workers. | [ADR-005](../09-adr/ADR-005-threading-model.md) |
| C7 | Offline license validation only (no server-side enforcement). | [Licensing](../08-delivery/03-licensing.md) |
| C8 | Solo/small-team build cadence; phased scope must be deliverable incrementally. | Project context |

## 12. Dependencies

| # | Dependency | Type | Notes |
|---|-----------|------|-------|
| D1 | PySide6 / Qt 6 | Runtime/UI | License terms (LGPL) must be honored in distribution. |
| D2 | pandas, pyarrow, charset-normalizer, openpyxl, xlrd, ijson, lxml | Parsing/engine | Locked; see [ADR-004](../09-adr/ADR-004-parsing-libraries.md). |
| D3 | PyInstaller + platform installers (Inno Setup/NSIS, macOS notarization, AppImage) | Packaging | [Packaging](../08-delivery/01-packaging-and-distribution.md). |
| D4 | Code-signing certificates (Windows) + Apple Developer ID (notarization) | Delivery | Procurement/cost dependency before signed releases. |
| D5 | CDN host for signed update manifest | Auto-update | Only optional network endpoint; [Auto-Update](../08-delivery/02-auto-update.md). |
| D6 | Asymmetric key infrastructure for license/update signing | Licensing/security | Private key custody is a critical operational dependency. |
| D7 | Persona sample datasets | GTM/onboarding | Per-segment demo files for trials and marketing. |

## 13. Risks & Mitigations

| # | Risk | Likelihood | Impact | Mitigation |
|---|------|:---------:|:------:|------------|
| R1 | Deterministic rules miss long-tail/edge defects, frustrating power users | Med | Med | Extensible rule engine + plugin SDK; prioritize high-impact rules from research; clear "no fix available" messaging; roadmap rule packs. |
| R2 | Large-file performance misses target on low-end hardware | Med | High | Streaming everywhere, Arrow-backed storage, spill/memory-map, row virtualization, cancellation; CI benchmarks gate releases. |
| R3 | Perpetual pricing strains long-term revenue vs. subscription | Med | Med | Paid major-version upgrades; Pro/Enterprise tiers; update-window entitlement. |
| R4 | Offline licensing is cracked/pirated | Med | Low-Med | Realistic anti-tamper (signed license, integrity checks) without DRM theater; price/UX so honest purchase is easiest path. |
| R5 | Trust/correctness failure (a fix corrupts data) damages brand | Low | High | Original never mutated; staging + preview + full undo; golden-file regression tests; determinism guarantee. |
| R6 | Enterprise (SAP/finance) sales cycle slows revenue | High | Med | Lead with self-serve Pro for cash flow; build Enterprise motion in parallel; design-for-enterprise from day one. |
| R7 | Cross-platform packaging/signing complexity delays macOS/Linux | Med | Med | Windows-first; phase macOS (v1.1) and Linux (v1.2); automate signing/notarization in CI. |
| R8 | Plugin system introduces instability or violates offline guarantee | Low | Med | Sandboxed lifecycle, manifest permissions, network blocked by default, failure isolation ([Plugin Lifecycle & Security](../04-plugins/03-plugin-lifecycle-and-security.md)). |
| R9 | Scope creep across capability areas dilutes MVP focus | Med | Med | Strict phase gating (§7); MVP defined as the core loop only. |
| R10 | Format edge cases (legacy XLS, malformed XML/JSON, exotic encodings) cause parse failures | Med | Med | Robust detection + plain-language parse errors; per-format golden tests; graceful degradation with overrides. |

## 14. Open Questions

| # | Question | Owner | Target resolution |
|---|----------|-------|-------------------|
| Q1 | Default target date/number format — auto-detect per locale, or ask once per session/profile? | Product/UX | Before v1.1 schema/profiles work |
| Q2 | How are "required columns" specified — inferred from a target template, user-tagged, or schema-driven? | Product | With schema validation (v1.1) |
| Q3 | Trial mechanism — time-limited (preferred) vs. row-limited vs. feature-gated? | Product/GTM | Before public beta |
| Q4 | Exact Pro price point and update-window length (e.g., 12 months)? | GTM | Before launch |
| Q5 | Enterprise packaging — per-seat vs. site license vs. consultant/agency model? | GTM | With Enterprise tier (v1.2) |
| Q6 | Which persona templates ship built-in first, and in what order? | Product | v1.2 profiles work |
| Q7 | Should a change-log/audit export be standard or a Pro/Enterprise differentiator? | Product/GTM | Before v1.1 |
| Q8 | macOS vs. Linux ordering if resourcing forces a choice? | Eng | Before v1.1 |
```
