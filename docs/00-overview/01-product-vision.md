# Product Vision

**Document:** 00-overview/01-product-vision.md
**Status:** Draft v1.0
**Last updated:** 2026-06-28
**Related:** [03-personas-and-use-cases.md](03-personas-and-use-cases.md), [02-glossary.md](02-glossary.md), [../01-requirements/01-functional-requirements.md](../01-requirements/01-functional-requirements.md), [../01-requirements/02-non-functional-requirements.md](../01-requirements/02-non-functional-requirements.md), [../02-architecture/11-security-and-privacy.md](../02-architecture/11-security-and-privacy.md), [../09-adr/ADR-001-no-ai-in-core.md](../09-adr/ADR-001-no-ai-in-core.md)

## Purpose

This document defines what Import Doctor is, the problem it solves, who it serves, and the principles that constrain every downstream decision in this specification suite. It is the north star for scope: when a feature debate arises, the answer should be traceable to the vision, value proposition, and guiding principles stated here. It is deliberately written to be durable across releases — implementation detail lives in the architecture and engine documents it references.

## Table of Contents

1. [Product in One Line](#1-product-in-one-line)
2. [Problem Statement](#2-problem-statement)
3. [Value Proposition](#3-value-proposition)
4. [The Three Guarantees](#4-the-three-guarantees-offline-no-ai-deterministic)
5. [Target Users](#5-target-users)
6. [What Success Looks Like](#6-what-success-looks-like)
7. [Scope Boundaries](#7-scope-boundaries)
8. [Competitive Positioning](#8-competitive-positioning)
9. [Guiding Principles](#9-guiding-principles)
10. [Non-Goals](#10-non-goals)
11. [Open Questions and Future](#11-open-questions-and-future)

---

## 1. Product in One Line

Import Doctor is an offline-first, cross-platform desktop **Data Quality Platform** that imports, validates, and repairs CSV / Excel (XLSX/XLS) / JSON / XML files, then exports clean output — with no data ever leaving the machine and no AI in the core engine.

It sits in the gap between the spreadsheet a person *has* and the strict schema a target system (ERP, HRIS, ATS, accounting package, BI tool) *demands*. It is the tool you run on a file *before* you hand it to a system that will otherwise reject it with a cryptic error.

---

## 2. Problem Statement

Across finance, HR, recruiting, supply chain, analytics, and enterprise IT, the spreadsheet is the universal intermediary for moving data into and out of business systems. That intermediary is also where data quality silently breaks down. The people who feel the pain are rarely programmers; they are accountants, payroll administrators, recruiters, inventory managers, and consultants who must coax a hand-edited file through a rigid, unforgiving importer.

### 2.1 The recurring failure pattern

The same loop repeats in every segment:

1. Export or assemble a spreadsheet (often merged from several sources).
2. Attempt to import it into a target system.
3. The import fails — or worse, *succeeds* with silently corrupted data.
4. Read a cryptic, row-numbered error log ("Invalid data in row 5", "Missing required field: X").
5. Open the source file, hunt for the offending cell among thousands of rows, hand-fix it.
6. Re-import. Hit the next error. Repeat for hours or days.

### 2.2 What actually goes wrong in the files

These are the concrete defects Import Doctor exists to find and repair. They recur across every persona:

| Category | Representative defects |
|---|---|
| **Formatting** | Mixed date formats (MM/DD/YYYY vs DD/MM/YYYY vs ISO), numbers stored as text, currency symbols and thousands separators inside numeric fields, leading zeros stripped from IDs/SKUs/ZIPs, scientific-notation truncation of long IDs |
| **Whitespace & case** | Leading/trailing spaces, non-breaking spaces, inconsistent casing ("hr manager" vs "HR Manager"), double spaces |
| **Encoding** | Non-UTF-8 bytes, mojibake from accented names, BOM markers, UTF-16 where ANSI/UTF-8 was expected |
| **Structure** | Multiple tables in one sheet, merged cells, embedded sub-headers, blank separator rows, hidden columns, ragged rows, unescaped delimiters/quotes |
| **Completeness** | Missing mandatory columns, empty required cells, partial records |
| **Validity** | Values outside valid ranges (dates of birth, amounts), malformed emails/phones, values not in an allowed enumeration (department codes, units of measure) |
| **Uniqueness** | Duplicate primary keys (employee IDs, invoice numbers, SKUs), near-duplicate rows from merging sources |
| **Consistency** | Header names that don't match the target template ("Emp_ID" vs "Employee ID"), units mixed within a column, sign conventions inverted |

### 2.3 The cost

The cost is asymmetric and, for some segments, severe:

- **Finance** operates with zero tolerance for bad data; a single copy-paste or formatting error has produced multi-million-dollar losses, and audit pressure means defects must be caught before, not after.
- **HR and SAP/ERP** work against rigid schemas where one blank in a not-null column can reject an entire ten-thousand-row load, and compliance fields are legally required.
- **Data analysts** routinely spend 60–80% of project time on data preparation rather than analysis.
- **Recruiters, inventory managers, and small-business owners** lose hours to repetitive manual cleanup that takes time away from their actual jobs.

The common thread: skilled people doing tedious, error-prone, manual data janitor work that a deterministic tool could do instantly and repeatably.

### 2.4 Why existing options fall short

- **Spreadsheets themselves** (Excel/Sheets) are where the data already lives, but their cleanup tooling is manual, ad-hoc, non-repeatable, and itself a source of error (silent type coercion, lost leading zeros).
- **Target-system importers** only tell you *that* something failed, usually after the fact, with poor diagnostics and no repair capability.
- **Cloud data-prep / onboarding SaaS** (e.g., embedded import widgets, hosted wrangling tools) require uploading sensitive data to a third party — a non-starter for finance, HR, and enterprise IT — and often carry recurring per-seat or per-row pricing.
- **Programmatic tooling** (pandas, R, OpenRefine, ETL platforms) is powerful but demands technical skill the primary personas do not have, and is overkill for a one-file fix.

Import Doctor's thesis: a *desktop* tool that combines the diagnostic clarity of a linter, the repair power of a refactoring IDE, and the privacy of fully local processing, aimed squarely at non-programmers handling business-critical files.

---

## 3. Value Proposition

> **Import Doctor finds every data quality problem in your file, explains each one in plain language, fixes them safely and reversibly, and proves the file is clean — all on your own machine, with results you can reproduce exactly.**

The proposition decomposes into five promises:

| Promise | What it means concretely | Where specified |
|---|---|---|
| **Diagnose** | One pass surfaces every issue, each with `rule_id`, severity, a plain-language message, a precise location, and a suggested fix. Issues stream into the UI incrementally so large files give feedback in under two seconds. | [../03-engine/01-rule-engine.md](../03-engine/01-rule-engine.md), [../03-engine/02-validation-rules-catalog.md](../03-engine/02-validation-rules-catalog.md) |
| **Explain** | No cryptic codes. Every message is actionable and written for a non-programmer. Raw technical detail goes to the log, never to the user dialog. | [../02-architecture/07-error-handling-and-logging.md](../02-architecture/07-error-handling-and-logging.md) |
| **Repair** | Auto-fix a single issue, bulk-fix all matching issues, or "Fix All" suggestions. Changes apply to a staging layer; the user previews a diff and an affected-row count before committing. The original source file is never mutated. | [../03-engine/06-fix-engine.md](../03-engine/06-fix-engine.md), [../03-engine/08-diff-engine.md](../03-engine/08-diff-engine.md) |
| **Trust** | Every fix is a reversible command with full undo/redo and an action history. Sessions are saved and crash-recoverable. The user is always in control of what changes. | [../03-engine/07-undo-redo.md](../03-engine/07-undo-redo.md), [../02-architecture/08-crash-recovery.md](../02-architecture/08-crash-recovery.md) |
| **Prove** | A single 0–100 Health Score with a per-dimension breakdown (Completeness, Validity, Uniqueness, Consistency, Accuracy, Timeliness) quantifies file quality before and after, and an optional change-log export documents exactly what was changed. | [../03-engine/05-health-score.md](../03-engine/05-health-score.md), [../03-engine/10-export-engine.md](../03-engine/10-export-engine.md) |

### 3.1 Quantified user outcomes

- Collapse the multi-cycle "import → fail → hunt → re-import" loop into a single local validate-fix-export pass.
- Turn 60–80% data-prep overhead into minutes.
- Make a previously one-off, error-prone manual cleanup *repeatable* via saved profiles and schemas.
- Guarantee that nothing sensitive leaves the machine, satisfying finance/HR/IT data-governance constraints with no policy exception required.

---

## 4. The Three Guarantees (Offline, No-AI, Deterministic)

These three guarantees are foundational product commitments, not features. They are load-bearing for trust in the target segments and are enforced architecturally, not just by policy.

### 4.1 Offline by default

- **No data ever leaves the machine.** All parsing, validation, fixing, and export happen locally. The `domain/` core has no network capability, and the application blocks network access by default.
- **No telemetry, no analytics, no phone-home.** Logs and crash reports are written locally only. See [../02-architecture/11-security-and-privacy.md](../02-architecture/11-security-and-privacy.md).
- **The only optional network call** is the auto-update check, which fetches a signed static JSON manifest, is fully user-controllable, and can be disabled without affecting any core function. See [../08-delivery/02-auto-update.md](../08-delivery/02-auto-update.md).
- **Licensing is offline.** License keys are signed files validated locally with asymmetric cryptography — no activation server, no phone-home required. See [../08-delivery/03-licensing.md](../08-delivery/03-licensing.md).

This guarantee is the single biggest differentiator against cloud SaaS for finance, HR, healthcare-adjacent, and enterprise IT buyers, who frequently cannot legally or contractually upload customer/employee/financial data to a third party.

### 4.2 No AI in the core

- The validation and fix engine contains **no machine learning, no LLMs, no probabilistic models** on the core path. See [../09-adr/ADR-001-no-ai-in-core.md](../09-adr/ADR-001-no-ai-in-core.md).
- Rules and fixers are explicit, declarative, inspectable logic. A user (or auditor) can read what a rule checks and what its fixer does.
- If AI is ever introduced, it lives in an **optional, out-of-core plugin** and never gates or alters the deterministic core path.

This matters because the core personas operate in audited, regulated, or high-stakes contexts where "the model decided" is not an acceptable explanation, and where reproducibility is mandatory.

### 4.3 Deterministic

- **Same input → same issues → same fixes, every time.** There is no randomness, no hidden state, no model drift on the core path.
- This makes results **auditable** (you can explain exactly why a value was flagged or changed), **reproducible** (re-running last quarter's profile on this quarter's file behaves identically), and **testable** (golden-file regression: dirty input → known-clean output).

Together, these three guarantees form the product's credibility moat in regulated and privacy-sensitive markets.

---

## 5. Target Users

Primary personas in priority order; full profiles and workflows are in [03-personas-and-use-cases.md](03-personas-and-use-cases.md).

| Priority | Persona | Core driver | Willingness to pay |
|---|---|---|---|
| 1 | Accountants / finance teams | Financial accuracy, audit/compliance, zero error tolerance | High |
| 2 | HR / payroll administrators | Compliance, payroll deadlines, rigid HRIS templates | Medium–High |
| 3 | Data analysts | Eliminate 60–80% data-prep overhead, large-file handling | High |
| 4 | SAP / ERP consultants | Migration cutovers, rigid schemas, enterprise budgets | Highest |
| — | Recruiters | Faster candidate loads into ATS | Medium |
| — | Inventory managers | Prevent stockouts from bad SKU/stock data | Medium |
| — | QA engineers | Validate CSV test fixtures and test-case imports | Low–Medium |
| — | Small-business owners | Affordable, simple, one-off fixes | Low (price-sensitive) |

The product is designed for the **non-programmer who handles business-critical files**, while remaining powerful enough (large files, schemas, profiles, plugins) that the technical personas (analysts, consultants, QA) find it credible.

---

## 6. What Success Looks Like

Success is defined at three horizons. (Metrics here are product-level outcomes; engineering targets live in [../07-quality/02-performance-and-benchmarks.md](../07-quality/02-performance-and-benchmarks.md).)

### 6.1 For the user (the lived experience)

- Open a file, and within two seconds see issues beginning to appear.
- Understand every issue without consulting a manual or a support engineer.
- Fix a thousand-instance problem with one reviewed bulk action, and undo it if wrong.
- Export a file that imports cleanly into the target system on the first try.
- Save the whole workflow as a profile and re-run it next month in seconds.
- Never worry about where the data went, because it never went anywhere.

### 6.2 For the product

- A first-time user can take a realistically dirty sample file from raw to clean export without training.
- The Health Score moves measurably from a low pre-fix value to a high post-fix value, and the user trusts it.
- Trial-to-paid conversion is strongest among the high-WTP segments (finance, HR, SAP/ERP, analysts).
- Re-use is high: users return for repeated imports and accumulate saved schemas/profiles, indicating the tool became part of a routine rather than a one-time rescue.

### 6.3 For the platform (durability)

- The rule catalog and parser/exporter set grow without destabilizing the core, because everything new arrives as a self-registering rule/fixer or an entry-point plugin.
- Third parties can ship plugins against a stable, versioned SDK without forking the app.
- The three guarantees remain intact through every release — verifiable, not aspirational.

### 6.4 Explicit success criteria (testable)

| Criterion | Target |
|---|---|
| First issues visible after open | < 2 seconds |
| Open + validate 1M rows / ~500MB | No UI freeze; memory bounded via streaming |
| Determinism | Identical issues/fixes across runs and machines for identical input (golden-file regression in CI) |
| Privacy | Zero outbound network traffic on the core path (verifiable in CI / by inspection) |
| Recoverability | Session restorable after an abnormal exit |

---

## 7. Scope Boundaries

### 7.1 In scope (the product)

- **Formats:** Import and export of CSV/TSV, Excel XLSX, legacy Excel XLS (import), JSON (incl. JSON Lines), and XML. See [../01-requirements/03-supported-formats.md](../01-requirements/03-supported-formats.md).
- **Validation:** A catalog of cell-, column-, row-, cross-row, and dataset-level rules; user-defined and inferred schemas; exact and fuzzy duplicate detection.
- **Repair:** Auto-fix, bulk-fix, "Fix All", staging, preview/diff, undo/redo, action history.
- **Quality reporting:** Health Score with per-dimension breakdown and drill-down to issues; optional change-log export.
- **Workflow persistence:** Sessions, profiles, schemas, export profiles; crash recovery.
- **Extensibility:** Built-in registry plus a third-party plugin system and versioned SDK.
- **Platform:** Windows, macOS, Linux desktop, fully offline.

### 7.2 In scope but post-MVP (documented capability, phased delivery)

- **Duplicate merge UI** — detection and grouping ship first; interactive merge is a documented capability. See [../03-engine/03-duplicate-detection.md](../03-engine/03-duplicate-detection.md).
- **Command palette**, full shortcut remapping, advanced theming.
- **Plugin marketplace / discovery surface** beyond manual install.

### 7.3 Out of scope (non-goals — see also §10)

- A live, two-way connector or integration that writes directly into ERP/CRM/HRIS systems. Import Doctor produces a clean *file*; it does not replace the target system's importer or API.
- A cloud service, hosted version, or any server-side processing of user data.
- A general-purpose ETL/orchestration platform, scheduler, or data pipeline runner.
- A spreadsheet editor or BI/visualization tool.
- AI/ML-driven cleaning on the core path (see §4.2).
- Database connectivity as a primary data source in MVP (files are the primary input).

These boundaries keep the product focused on its single, sharp job: making a *file* clean and provably correct, locally.

---

## 8. Competitive Positioning

Import Doctor occupies a deliberately distinct quadrant: **local, deterministic, repair-capable, non-programmer-friendly.** No incumbent category holds all four.

### 8.1 Category comparison

| Dimension | **Import Doctor** (offline desktop) | Cloud data-prep / import SaaS | Free / legacy tools (Excel, OpenRefine, scripts) |
|---|---|---|---|
| Data location | 100% local; never uploaded | Uploaded to vendor cloud | Local (Excel/OpenRefine) or wherever script runs |
| Privacy posture | Strong guarantee; no telemetry | Weak for sensitive data; subject to vendor terms | Local but no governance/audit story |
| Determinism / auditability | Guaranteed, reproducible, no AI | Often opaque; may include ML matching | Manual = non-reproducible; scripts = reproducible but require code |
| Repair (not just detect) | Auto + bulk + reversible, staged | Often detect/transform, varies | Manual; OpenRefine has facets; scripts ad-hoc |
| Skill required | Non-programmer | Low–medium | High (scripts) or tedious (manual) |
| Large files | Streaming, 1M rows / ~500MB | Vendor-dependent | Excel row limits; pandas needs RAM/skill |
| Pricing model | One-time perpetual + trial; tiers | Recurring per-seat / per-row | Free (Excel/OpenRefine bundled cost) |
| Offline operation | Yes, by design | No | Yes (Excel/OpenRefine) |
| Quality scoring | Health Score + dimensions | Varies | None |

### 8.2 Positioning statements

- **vs. Cloud SaaS:** "Same diagnostic and repair power, but your data never leaves your laptop, there's no subscription, and results are deterministic and auditable." Wins on privacy, governance, total cost, and reproducibility.
- **vs. Free/legacy (Excel, manual):** "Stop hunting cells by hand. Every issue found, explained, and fixed in bulk — reversibly — with proof the file is clean." Wins on speed, repeatability, safety (never mutates source), and clarity.
- **vs. Programmatic (pandas/OpenRefine/scripts):** "Get the rigor of a validation pipeline without writing or maintaining code, and hand a repeatable profile to non-technical colleagues." Wins on accessibility and shareable, packaged workflows.
- **vs. Target-system importers:** "We're the step *before* the importer — we make the file the importer will actually accept, and tell you in plain language what was wrong." Complementary, not competing.

### 8.3 Where we deliberately do not compete

We do not try to be a cheaper Alteryx, a local Tableau, or a connector marketplace. The wedge is narrow and defensible: **fix a file, locally, provably.**

---

## 9. Guiding Principles

These principles resolve trade-offs throughout the suite. When two designs conflict, prefer the one more aligned with these, in order.

1. **Privacy is a guarantee, not a setting.** Local-only is enforced by architecture (the domain core cannot do I/O or network). Any feature that would weaken this is rejected or made strictly optional and off by default.
2. **Determinism over cleverness.** A predictable, explainable result beats a smarter-but-opaque one. No AI on the core path.
3. **Never mutate the source.** All changes happen in a staging layer; the original file is sacrosanct until the user exports.
4. **Reversibility everywhere.** Every change is an undoable command. The user can always get back to where they were.
5. **Plain language, always.** Messages are for accountants and recruiters, not compilers. Technical detail goes to the log.
6. **Show before you change.** Bulk and automated operations always present a diff and an affected-row count for explicit confirmation.
7. **Stream, don't stall.** Chunked/streaming processing everywhere; the UI fills incrementally and never freezes; very large files are handled by design.
8. **The core stays pure.** Hexagonal architecture with a strict inward dependency rule; the domain depends on nothing heavy. Enforced by CI import-lint. See [../09-adr/ADR-002-hexagonal-architecture.md](../09-adr/ADR-002-hexagonal-architecture.md).
9. **Extensible without forking.** New rules, fixers, parsers, exporters, and schemas arrive via self-registration or entry-point plugins against a stable, versioned SDK.
10. **Trust is earned by control.** Preview, undo, action history, saved sessions, crash recovery, and quantified Health Score exist so the user always feels in command of their data.
11. **Accessible and keyboard-first.** Full keyboard operability, screen-reader labels, colorblind-safe severity colors, scalable UI.
12. **Spec discipline.** Canonical names are used consistently across all 52 documents; decisions are recorded as ADRs; the glossary is the shared vocabulary.

---

## 10. Non-Goals

To prevent scope creep, the following are explicitly *not* what Import Doctor is:

- It is **not** a cloud service or a SaaS with a desktop client. There is no server-side processing of user data.
- It is **not** an ETL/orchestration platform, job scheduler, or pipeline runner.
- It is **not** a database client or a primary database-ingestion tool (files are the input in MVP).
- It is **not** a spreadsheet editor, BI dashboard, or charting tool.
- It is **not** an AI/ML data-cleaning product. Determinism is a feature, not a limitation.
- It is **not** a direct integration that pushes data into ERP/CRM/HRIS systems. It produces a clean file; the user (or a future, optional plugin) performs the import.
- It does **not** collect telemetry or require an internet connection to function.

---

## 11. Open Questions and Future

| Topic | Status | Notes |
|---|---|---|
| Database sources/sinks | Future | Could arrive as parser/exporter plugins without violating the file-first core. |
| Optional AI assistance | Future, gated | Only as an out-of-core plugin per ADR-001; must never gate the deterministic core. |
| Direct target-system push (QuickBooks, Workday, SAP) | Future, plugin | An *export* plugin could write via a target API, but the offline core remains the default. |
| Plugin marketplace / discovery | Post-MVP | Manual install first; curated discovery later. |
| Team/shared profile distribution | Future | Profiles and schemas are already serializable; a sharing workflow is a candidate. |
| Collaborative / multi-user sessions | Out of scope (single-user desktop) | Revisit only if strong demand emerges. |

These are tracked here so the vision stays stable while leaving clearly marked room to grow. Any change to the three guarantees (§4) requires a new ADR.
