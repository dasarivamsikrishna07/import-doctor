# Personas and Use Cases

**Document:** 00-overview/03-personas-and-use-cases.md
**Status:** Draft v1.0
**Last updated:** 2026-06-28
**Related:** [01-product-vision.md](01-product-vision.md), [02-glossary.md](02-glossary.md), [../01-requirements/01-functional-requirements.md](../01-requirements/01-functional-requirements.md), [../03-engine/02-validation-rules-catalog.md](../03-engine/02-validation-rules-catalog.md), [../03-engine/04-schema-validation.md](../03-engine/04-schema-validation.md), [../05-ui-ux/03-screens-and-layouts.md](../05-ui-ux/03-screens-and-layouts.md)

## Purpose

This document defines the people Import Doctor is built for and the concrete, end-to-end workflows they perform. It pairs detailed personas (goals, context, pain, the specific Import Doctor capabilities they rely on) with named use-case narratives written as user story + steps + expected outcome. Together they translate the [product vision](01-product-vision.md) into testable, design-driving scenarios, and they are the source of truth for requirements traceability.

## Table of Contents

1. [How to Use This Document](#1-how-to-use-this-document)
2. [Persona Summary](#2-persona-summary)
3. [Primary Personas](#3-primary-personas)
4. [Secondary Personas](#4-secondary-personas)
5. [Capability Map (Persona → Features)](#5-capability-map-persona--features)
6. [Use-Case Narratives](#6-use-case-narratives)
7. [Cross-Cutting Acceptance Themes](#7-cross-cutting-acceptance-themes)
8. [Open Questions and Future](#8-open-questions-and-future)

---

## 1. How to Use This Document

Personas are archetypes, not real individuals; they exist to keep design decisions anchored to real needs. Use-case narratives (§6) are the concrete, demonstrable workflows that requirements and tests trace back to. Each narrative follows a fixed shape:

- **Actor** — the persona.
- **User story** — "As a …, I want …, so that …".
- **Preconditions** — state before the workflow starts.
- **Steps** — the end-to-end path through the product.
- **Expected outcome** — the observable, testable result.
- **Capabilities exercised** — the Import Doctor features involved (linked to specs).

---

## 2. Persona Summary

| Persona | Priority | Import frequency | Pain severity | Tech skill | Willingness to pay | Defining constraint |
|---|---|---|---|---|---|---|
| Accountant / finance | 1 | Monthly/quarterly + year-end | High | Medium | High | Zero error tolerance; audit pressure |
| HR / payroll admin | 2 | Weekly/bi-weekly + ad-hoc | High | Medium | Medium–High | Compliance; rigid HRIS templates; payroll deadlines |
| Data analyst | 3 | Very frequent (per project) | High | High | High | 60–80% time lost to data prep; large files |
| SAP / ERP consultant | 4 | Project cutovers (large) | Very high | High | Highest | Rigid schemas; cryptic logs; massive volumes |
| Recruiter | secondary | Weekly / on-demand | Medium | Low–Medium | Medium | ATS rejects; messy candidate data |
| Inventory manager | secondary | Daily / periodic | High | Medium | Medium | SKU/stock integrity; stockout cost |
| QA engineer | secondary | Project-based | Medium | Medium | Low–Medium | Malformed CSV fixtures; test-case imports |
| Small-business owner | secondary | Sporadic | Medium | Low | Low | Tight budget; needs simplicity |

The two shared truths across all personas: (1) the source data lives in spreadsheets and is dirty in predictable ways, and (2) the target system's importer is rigid and gives poor diagnostics. Import Doctor inserts a deterministic, local clean-and-prove step between them.

---

## 3. Primary Personas

### 3.1 Priya — Senior Accountant / Financial Analyst (Priority 1)

- **Role & context:** Works in a mid-to-large company's finance team. Imports trial balances, journal entries, invoices, and bank reconciliations between Excel and accounting/ERP systems (QuickBooks, Sage, NetSuite, SAP FI/CO). Often uploads thousands of transaction lines mid-period.
- **Goals:** Get every batch to import correctly on the first attempt; keep the books accurate; be able to prove to an auditor exactly what was changed and why.
- **Context constraints:** Mission-critical data; audit and compliance pressure; a single typo can cost a fortune. Sensitive financial data cannot be uploaded to a cloud service.
- **Pains:** Numbers stored as text, currency symbols and thousands separators in amount columns, mixed date formats, lost leading zeros on account numbers, duplicate invoice numbers, debits not balancing, cryptic "invalid data in row N" rejects.
- **Tech skill:** Comfortable in Excel (formulas, pivot tables); not a programmer.
- **Import Doctor workflows used:** Open XLSX/CSV → validate against a saved finance *schema* and *profile* → review *issues* sorted by *severity* → *bulk-fix* number/date/currency normalization with *preview* → confirm *Health Score* reaches target → export clean CSV plus a change-log for the audit trail. The offline guarantee is the deciding factor in adoption.

### 3.2 Hassan — HR / Payroll Administrator (Priority 2)

- **Role & context:** Manages employee records, onboarding, benefits, and payroll for a company on an HRIS (Workday, BambooHR, SuccessFactors, ADP). Routinely bulk-updates the HRIS from spreadsheets assembled from multiple sources.
- **Goals:** Run payroll and onboarding without failed imports; satisfy compliance (required fields present, valid SSNs/dates); avoid last-minute scrambles before a payroll deadline.
- **Context constraints:** Rigid templates (exact headers, MM/DD/YYYY dates, mandatory fields). One blank required cell can reject a record. Employee PII must never leave the machine.
- **Pains:** Header mismatches ("Emp_ID" vs "Employee ID"), inconsistent name casing, accented-name encoding corruption, dates of birth out of range, duplicate employee IDs, missing mandatory fields, cryptic "Missing required field: X".
- **Tech skill:** Medium; relies on Excel TRIM/UPPER/VLOOKUP today.
- **Import Doctor workflows used:** Apply an "HR onboarding" *profile* and *schema* → fix *encoding* and *whitespace*/case issues in bulk → detect *duplicate* employee IDs → confirm all required columns present → *preview* changes → export to the HRIS template; re-run the same profile every cycle for repeatability.

### 3.3 Dana — Data Analyst (Priority 3)

- **Role & context:** Ingests, cleans, and merges datasets (sales, survey, log, CRM exports) before analysis in Python/R/BI tools. Spends most of the project on preparation.
- **Goals:** Cut data-prep time dramatically; handle very large files without crashing; have an auditable record of every cleaning step.
- **Context constraints:** Large CSVs that don't fit comfortably in memory; sometimes restricted data that should stay local.
- **Pains:** Inconsistent field names, mixed types in a column, hidden nulls vs zeros, multiple tables in one sheet, BOM/encoding issues, IDs truncated to scientific notation, phone/email/date format chaos.
- **Tech skill:** High (pandas, SQL) — but wants to avoid writing throwaway cleanup scripts and wants something shareable with non-technical colleagues.
- **Import Doctor workflows used:** *Streaming* open of large files → *schema inference* to draft a schema → run full *rule* set → *diff*-reviewed *bulk-fix* of type/format normalization → *Health Score* per *dimension* to confirm quality → export to CSV/JSON for downstream tooling; saves a *profile* to standardize the team's intake.

### 3.4 Marco — SAP / ERP Migration Consultant (Priority 4)

- **Role & context:** Migrates legacy data into SAP S/4HANA and other ERPs (FI, MM, SD) during cutovers, plus periodic batch loads (material masters, price updates). Works with very large CSV/fixed-width files.
- **Goals:** Pass load validation on the first attempt; avoid project-delaying rejects; pre-validate against rigid SAP field rules before touching the migration tooling.
- **Context constraints:** Extremely rigid templates; mandatory custom fields; millions of records; encoding/locale traps in international rollouts; client data confidentiality.
- **Pains:** A single comma, missing header, blank not-null field, or unknown master-data code halts a load; cryptic LSMW/Migration-Cockpit logs; repetitive transformations (split addresses, convert text-to-number, reformat dates).
- **Tech skill:** High; writes Excel macros and sometimes ABAP, but wants a faster, repeatable pre-validation step.
- **Import Doctor workflows used:** Define/import a strict *schema* mirroring SAP field rules → validate huge files via *streaming* with *cancellation* available → use *enum*/*regex*/*required* constraints to flag master-data and mandatory-field violations → *bulk-fix* deterministic transforms → export to the SAP template; potentially a *plugin* encapsulating client-specific SAP rules.

---

## 4. Secondary Personas

### 4.1 Renee — Recruiter / Talent Acquisition

- **Context:** Loads candidate lists into an ATS (Greenhouse, Lever, Bullhorn) from career-fair exports, job boards, and referrals.
- **Goals:** Get candidates into the ATS without rewriting CSVs; spend time on hiring, not data janitor work.
- **Pains:** Multiple emails in one cell, duplicate candidates by email, accented-name encoding breaks, header mismatches, full name needing split into first/last, mixed phone/date formats.
- **Import Doctor workflows:** Trim/case-normalize → *split-column* fixers → email/phone *validity* rules → *fuzzy duplicate* detection by email/name → export to ATS template.

### 4.2 Ingrid — Inventory / Operations Manager

- **Context:** Maintains SKU catalogs and stock levels; exports from POS/WMS to Excel and re-imports into ERP/e-commerce (NetSuite, Shopify, Cin7).
- **Goals:** Prevent stockouts and oversells caused by bad data; keep SKUs unique and units consistent.
- **Pains:** Duplicate/missing SKUs, leading zeros lost on UPCs, inconsistent units of measure, invalid dates, unknown categories, merged cells misaligning data.
- **Import Doctor workflows:** *Schema* with unique-SKU and enum-unit constraints → *duplicate detection* on SKU → leading-zero/format *fixers* → export to platform template.

### 4.3 Quinn — QA Engineer / Software Tester

- **Context:** Builds CSV test fixtures and imports test cases into test-management tools (TestRail, Xray). Tests data-import features with edge-case files.
- **Goals:** Stop wasting time on flaky runs caused by malformed fixtures; validate that test data matches an expected schema.
- **Pains:** Unescaped commas/quotes, stray carriage returns, multi-line cells, encoding edge cases, formula-injection-looking cells, header mismatches with the target tool.
- **Import Doctor workflows:** Run structural/CSV-syntax *rules* → validate against an expected *schema* → confirm a clean *Health Score* before using the fixture; reuses Import Doctor as a deterministic gate in a test-prep step.

### 4.4 Sam — Small-Business Owner / Operator

- **Context:** Runs a small business; uses spreadsheets as ad-hoc CRM/accounting/inventory; occasionally migrates data between QuickBooks, Shopify, a CRM.
- **Goals:** Affordable, simple, one-time fixes; clear results without learning a data tool.
- **Pains:** Mismatched columns, currency/date format mismatches, hidden special characters, missing mandatory columns, duplicates from merging files, lost evenings on cleanup.
- **Import Doctor workflows:** Open file → "Fix All" suggested safe fixes with *preview* → remove blank rows/duplicates → export; values simplicity and the one-time perpetual *license*.

---

## 5. Capability Map (Persona → Features)

| Capability | Priya (Acct) | Hassan (HR) | Dana (Analyst) | Marco (SAP) | Renee (Rec) | Ingrid (Inv) | Quinn (QA) | Sam (SMB) |
|---|:--:|:--:|:--:|:--:|:--:|:--:|:--:|:--:|
| Multi-format import (CSV/XLSX/XLS/JSON/XML) | ● | ● | ● | ● | ● | ● | ● | ● |
| Large-file streaming | ○ | ○ | ● | ● | ○ | ● | ○ | ○ |
| Schema definition / validation | ● | ● | ● | ● | ○ | ● | ● | ○ |
| Schema inference | ○ | ○ | ● | ○ | ○ | ○ | ● | ○ |
| Date/number/currency normalization | ● | ● | ● | ● | ○ | ● | ○ | ● |
| Encoding / whitespace / case fixers | ○ | ● | ● | ● | ● | ○ | ● | ● |
| Split / merge column fixers | ○ | ○ | ● | ● | ● | ● | ○ | ○ |
| Duplicate detection (exact + fuzzy) | ● | ● | ● | ● | ● | ● | ○ | ● |
| Bulk-fix / Fix All | ● | ● | ● | ● | ● | ● | ○ | ● |
| Preview + diff before commit | ● | ● | ● | ● | ● | ● | ● | ● |
| Undo/redo + action history | ● | ● | ● | ● | ● | ● | ○ | ● |
| Health Score + dimensions | ● | ● | ● | ● | ○ | ● | ● | ○ |
| Profiles (reusable rule sets) | ● | ● | ● | ● | ● | ● | ● | ○ |
| Change-log export (audit) | ● | ● | ● | ● | ○ | ○ | ● | ○ |
| Offline / no-cloud guarantee | ● | ● | ● | ● | ○ | ○ | ○ | ○ |
| Plugins / SDK | ○ | ○ | ○ | ● | ○ | ○ | ○ | ○ |

● = core to this persona's workflow ○ = used occasionally / nice-to-have

---

## 6. Use-Case Narratives

Twelve end-to-end scenarios. Each is testable and traces to capabilities in the engine and UI specs.

### UC-01 — Import a trial balance into the ERP without rejects (Accountant)

- **Actor:** Priya (Accountant)
- **User story:** As an accountant, I want to clean a trial-balance export before importing it into our ERP, so that the import succeeds on the first try and I can prove what changed.
- **Preconditions:** A `trial_balance_Q2.xlsx` with amounts stored as text, `$`/comma in amount cells, mixed date formats, and a few duplicate account rows. A saved "Finance — TB" *profile* and *schema* exist.
- **Steps:**
  1. Open the XLSX (parsed via streaming openpyxl into a *Dataset*).
  2. Apply the "Finance — TB" *profile* and *schema*; validation runs on a *worker*, *issues* streaming into the grid within ~2s.
  3. Sort *issues* by *Severity*; address ERRORs first (text-as-number, currency symbols, invalid dates).
  4. Select the "numbers stored as text" *issue* group and choose **Bulk-fix**; review the *diff* and affected-row count; **Apply**.
  5. Repeat bulk-fix for currency stripping and date normalization.
  6. Resolve duplicate account rows via *duplicate detection* output.
  7. Confirm the *Health Score* rises to the target with no remaining ERRORs.
  8. Export clean CSV in the ERP's template **and** an optional change-log.
- **Expected outcome:** ERP import succeeds first time; the change-log documents every transformation for audit; the source XLSX is unmodified.
- **Capabilities exercised:** parsing, schema validation, rule engine, bulk-fix/staging/preview, duplicate detection, Health Score, export + change-log. See [../03-engine/06-fix-engine.md](../03-engine/06-fix-engine.md), [../03-engine/10-export-engine.md](../03-engine/10-export-engine.md).

### UC-02 — Onboard new hires into the HRIS on a deadline (HR)

- **Actor:** Hassan (HR admin)
- **User story:** As an HR admin, I want to validate a new-hire spreadsheet against our HRIS template, so that payroll runs on time without failed records.
- **Preconditions:** `new_hires_June.csv` with header mismatches, accented names showing mojibake, inconsistent name casing, two duplicate employee IDs, and one missing required `StartDate`.
- **Steps:**
  1. Open the CSV; *charset detection* flags an encoding mismatch.
  2. Apply the "HR Onboarding" *profile* + *schema* (required columns, MM/DD/YYYY dates, valid email).
  3. Fix the *encoding* issue (re-decode), then *bulk-fix* whitespace and name casing.
  4. Resolve the duplicate employee IDs via *duplicate group* review.
  5. The missing `StartDate` ERROR cannot be auto-fixed; Hassan edits the single cell directly (still a reversible *fix command*).
  6. Confirm zero remaining ERRORs and required-column completeness via the *Health Score* Completeness dimension.
  7. Export to the HRIS CSV template.
- **Expected outcome:** HRIS import succeeds; no compliance/required-field rejects; PII never left the machine.
- **Capabilities exercised:** charset detection, schema validation (required/enum/regex), encoding/whitespace/case fixers, duplicate detection, manual reversible edit, completeness scoring. See [../03-engine/04-schema-validation.md](../03-engine/04-schema-validation.md).

### UC-03 — Clean and standardize a large sales export for analysis (Analyst)

- **Actor:** Dana (Analyst)
- **User story:** As an analyst, I want to clean a multi-hundred-MB sales CSV without it freezing my machine, so that I can move to analysis quickly with an auditable cleaning record.
- **Preconditions:** `sales_2026_raw.csv` (~600MB, ~1M+ rows) with mixed phone formats, casing inconsistencies, blank-vs-null ambiguity, and BOM.
- **Steps:**
  1. Open via *streaming*; *row-window virtualization* keeps the grid responsive; first *issues* appear in <2s.
  2. Use **Infer schema** to draft a *Schema* from a sample; adjust types.
  3. Run the full *rule* set; *issues* stream in batches without UI freeze.
  4. Bulk-fix phone/date normalization and trim/casing; review each *diff*.
  5. Inspect the per-*dimension* *Health Score* to confirm Validity and Consistency improved.
  6. Export to CSV/JSON; save a reusable *profile* for the team.
- **Expected outcome:** Large file cleaned with bounded memory and no freeze; deterministic, repeatable profile produced; downstream tools ingest the output cleanly.
- **Capabilities exercised:** large-file streaming, schema inference, batched validation, bulk-fix/diff, Health Score dimensions, profile save, export. See [../02-architecture/06-large-file-streaming.md](../02-architecture/06-large-file-streaming.md).

### UC-04 — Pre-validate a material-master file before an SAP load (SAP Consultant)

- **Actor:** Marco (SAP consultant)
- **User story:** As an SAP consultant, I want to pre-validate a material-master file against SAP's field rules locally, so that the migration load doesn't fail on cryptic errors.
- **Preconditions:** `material_master_upload.csv` (very large) with blank not-null fields, unknown unit-of-measure codes, over-length descriptions, and a numeric-precision issue. A strict *schema* mirrors SAP field rules.
- **Steps:**
  1. Import the strict *Schema* (required, enum for UoM, regex/length, numeric range).
  2. Open and validate via *streaming*; if needed, *cancel* and adjust.
  3. Review typed *issues*: missing mandatory fields (ERROR), unknown UoM (ERROR, enum violation), length/precision (WARNING).
  4. Bulk-fix deterministic transforms (precision rounding, trimming); flag enum violations that need master-data decisions for manual handling.
  5. Confirm zero ERRORs; export to the SAP template.
- **Expected outcome:** The SAP load passes validation first time; cryptic-log debugging is avoided; the pre-validation step is repeatable across files and reusable as a *plugin* of client rules.
- **Capabilities exercised:** schema import (enum/regex/range/required), streaming + cancellation, typed issues, bulk-fix, export; optional plugin. See [../04-plugins/01-plugin-architecture.md](../04-plugins/01-plugin-architecture.md).

### UC-05 — Bulk-load candidates into the ATS (Recruiter)

- **Actor:** Renee (Recruiter)
- **User story:** As a recruiter, I want to clean a career-fair candidate list, so that it imports into our ATS without per-row errors.
- **Preconditions:** `candidates_fair.csv` with multiple emails in one cell, "Full Name" not split, duplicate candidates by email, trailing spaces.
- **Steps:**
  1. Open the CSV; apply the "ATS Intake" *profile*.
  2. Use the **split-column** *fixer* on the multi-email and full-name cells (preview first).
  3. Bulk-trim whitespace; normalize email case.
  4. Run *fuzzy duplicate detection* on email/name; review *duplicate groups*; keep representative rows.
  5. Export to the ATS template.
- **Expected outcome:** ATS bulk import succeeds; no duplicate-interview assignments; recruiter spends minutes, not hours.
- **Capabilities exercised:** split-column fixer, whitespace/case fixers, fuzzy duplicate detection, profiles, export. See [../03-engine/03-duplicate-detection.md](../03-engine/03-duplicate-detection.md).

### UC-06 — Reconcile an inventory update with unique SKUs (Inventory Manager)

- **Actor:** Ingrid (Inventory manager)
- **User story:** As an inventory manager, I want to validate a stock-update file for duplicate/missing SKUs and bad units, so that I don't cause stockouts or oversells.
- **Preconditions:** `stock_update_June.csv` with duplicate SKUs, UPCs missing leading zeros, an unknown unit code, and a blank `OnHand`.
- **Steps:**
  1. Open the file; apply a *schema* with unique-SKU, enum-unit, and numeric-OnHand constraints.
  2. Review *issues*: duplicate SKU (ERROR), restore-leading-zeros (WARNING), unknown unit (ERROR), blank OnHand (ERROR).
  3. *Duplicate detection* groups the duplicate SKUs; choose the *representative row*.
  4. Bulk-fix leading-zero restoration; correct the unit via enum mapping; fill/confirm OnHand.
  5. Confirm Uniqueness and Validity dimensions are clean; export to the platform template.
- **Expected outcome:** Inventory import is accurate; SKUs unique; stock numbers valid; no silent misalignment.
- **Capabilities exercised:** schema (unique/enum/numeric), duplicate detection, format fixers, Health Score (Uniqueness/Validity), export.

### UC-07 — Validate CSV test fixtures before a test run (QA Engineer)

- **Actor:** Quinn (QA engineer)
- **User story:** As a QA engineer, I want to verify my CSV fixtures are structurally valid and match the expected schema, so that test failures reflect real bugs, not bad data.
- **Preconditions:** `fixture_orders.csv` with an unescaped quote, a stray carriage return inside a field, and a header that doesn't match the expected schema.
- **Steps:**
  1. Open the fixture; structural/CSV-syntax *rules* flag the unescaped quote and embedded newline.
  2. Validate against the expected *Schema*; the header mismatch is flagged.
  3. Fix structural issues; rename header via fixer.
  4. Confirm a clean *Health Score* (zero ERRORs) — the fixture is now a trustworthy gate.
- **Expected outcome:** Fixtures are deterministically validated; flaky data-induced failures eliminated; the check is reproducible in a test-prep step.
- **Capabilities exercised:** structural/CSV rules, schema validation, fixers, Health Score gate. See [../03-engine/02-validation-rules-catalog.md](../03-engine/02-validation-rules-catalog.md).

### UC-08 — One-click cleanup for a small-business migration (Small-Business Owner)

- **Actor:** Sam (SMB owner)
- **User story:** As a business owner, I want a simple way to clean a customer list before importing it into my new CRM, so that I don't lose an evening fixing spreadsheets.
- **Preconditions:** `customers.csv` with blank rows, duplicate customers, mixed date formats, and currency symbols in a balance column.
- **Steps:**
  1. Open the file; click **Fix All** to apply suggested safe fixes.
  2. Review the consolidated *preview* (diff + affected counts) and **Apply**.
  3. Remove duplicates from the *duplicate group* view.
  4. Export to the CRM template.
- **Expected outcome:** Clean file in minutes with minimal decisions; original preserved; affordable one-time license, no subscription.
- **Capabilities exercised:** Fix All, preview/diff, duplicate detection, export. See [../03-engine/06-fix-engine.md](../03-engine/06-fix-engine.md).

### UC-09 — Recover work after a crash mid-cleanup (Cross-persona)

- **Actor:** Any (illustrated with Dana)
- **User story:** As a user, I want my work restored after my machine crashes mid-cleanup, so that I don't redo hours of fixes.
- **Preconditions:** A *session* with dozens of committed *fix commands*; the app exits abnormally (power loss).
- **Steps:**
  1. Throughout the session, *write-ahead journaling* flushed the session + applied-fix *journal* to an *autosave* file (atomic writes).
  2. On restart, Import Doctor detects the abnormal exit and offers to restore.
  3. The user accepts; the *session*, applied fixes, active *schema*, and view state are reconstructed.
- **Expected outcome:** No committed work lost; the user resumes exactly where they were.
- **Capabilities exercised:** sessions, write-ahead journaling, autosave, crash recovery. See [../02-architecture/08-crash-recovery.md](../02-architecture/08-crash-recovery.md).

### UC-10 — Undo a wrong bulk fix (Cross-persona)

- **Actor:** Any (illustrated with Priya)
- **User story:** As a user, I want to undo a bulk fix I shouldn't have applied, so that I can correct course without losing other work.
- **Preconditions:** A bulk *transaction* was applied to thousands of cells but used the wrong target format.
- **Steps:**
  1. Open the *Action History* panel; the bulk op appears as a single grouped *transaction*.
  2. Press Ctrl+Z (or jump-to-state in the history); the entire bulk fix reverts atomically.
  3. Re-run the bulk fix with the correct parameter and *preview*; **Apply**.
- **Expected outcome:** The erroneous change is fully reversed in one step; subsequent unrelated fixes are unaffected (linear history, grouped bulk).
- **Capabilities exercised:** command pattern, grouped transactions, undo/redo, action history. See [../03-engine/07-undo-redo.md](../03-engine/07-undo-redo.md).

### UC-11 — Reuse a saved profile across periods (Accountant / HR / Analyst)

- **Actor:** Priya (also applies to Hassan, Dana)
- **User story:** As a recurring importer, I want to re-run last period's validation/fix workflow on this period's file, so that cleanup is fast and identical each time.
- **Preconditions:** A saved *profile* (enabled rules + parameters) and *schema* from a prior period; a new file with the same shape.
- **Steps:**
  1. Open the new file; select the saved *profile* and *schema*.
  2. Validation and suggested fixes run deterministically — same rules, same behavior.
  3. Review the (smaller) *issue* list, *bulk-fix*, confirm *Health Score*, export.
- **Expected outcome:** Recurring import collapses to a few minutes; results are deterministic and comparable period-over-period.
- **Capabilities exercised:** profiles, schemas, deterministic engine, Health Score. See [../02-architecture/09-session-management.md](../02-architecture/09-session-management.md).

### UC-12 — Extend Import Doctor with a custom rule plugin (SAP Consultant / Analyst)

- **Actor:** Marco (also applies to Dana)
- **User story:** As a power user, I want to package client-specific validation rules as a plugin, so that my whole team applies the same checks without modifying the app.
- **Preconditions:** A plugin built against the versioned *Plugin SDK*, declaring `importdoctor.rules`/`importdoctor.fixers` *entry points* and a valid *manifest* (`plugin.toml` with `api_version`, permissions).
- **Steps:**
  1. Install the plugin package; Import Doctor *discovers* it via entry points.
  2. The *plugin lifecycle* validates the manifest, checks `api_version` compatibility, loads, inits, and registers the rules into the *RuleRegistry*.
  3. The custom rules appear alongside built-ins and run in validation; a faulty plugin is isolated and cannot crash the app; network stays blocked per the offline guarantee.
- **Expected outcome:** Team-wide custom checks applied consistently; core stability and the offline guarantee preserved.
- **Capabilities exercised:** plugin discovery (entry points), SDK, manifest validation, lifecycle + failure isolation, registry. See [../04-plugins/03-plugin-lifecycle-and-security.md](../04-plugins/03-plugin-lifecycle-and-security.md), [../09-adr/ADR-003-plugin-entrypoints.md](../09-adr/ADR-003-plugin-entrypoints.md).

---

## 7. Cross-Cutting Acceptance Themes

These hold across every use case and are the recurring acceptance criteria for persona workflows:

1. **Source is never mutated.** Every narrative ends with an *export*; the input file is untouched.
2. **Nothing leaves the machine.** No use case requires network; all are fully offline.
3. **Determinism.** Re-running any narrative on the same input yields the same issues and fixes.
4. **Preview before commit.** Every bulk/automated change shows a diff + affected count.
5. **Reversibility.** Every change (including manual single-cell edits) is undoable.
6. **Plain-language issues.** No narrative requires the user to interpret a stack trace or error code.
7. **Responsiveness.** Even on large files, first issues appear in <2s and the UI never freezes.
8. **Proof of quality.** The *Health Score* (with dimensions) lets the user confirm the file is clean before export.

---

## 8. Open Questions and Future

| Topic | Status | Notes |
|---|---|---|
| Interactive duplicate **merge** UI | Post-MVP | Detection/grouping ship first; merge is a documented capability ([../03-engine/03-duplicate-detection.md](../03-engine/03-duplicate-detection.md)). |
| Persona-specific starter profiles/schemas | Candidate | Ship built-in "HR Onboarding", "Finance — TB", "ATS Intake", "Inventory" presets. |
| Direct push to target systems (QuickBooks/Workday/SAP) | Future, plugin | Would be an optional export plugin; offline core remains default ([01-product-vision.md](01-product-vision.md) §11). |
| Shared/team profile distribution | Future | Profiles/schemas are serializable; a sharing workflow is a candidate. |
| Guided wizard mode for SMB persona | Candidate | A simplified linear flow over the same engine for low-tech-skill users. |
