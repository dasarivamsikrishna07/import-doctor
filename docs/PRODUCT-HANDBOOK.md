# Import Doctor — Product Handbook

**v0.9.0-beta · everything needed to demonstrate, sell, support and explain the product.**

Written from the codebase as it actually stands, including the parts that are not finished. Rule
counts, scope distribution, dimension weights, the template list and every demo figure are read
from source or measured from real runs. Business figures are deliberately absent — see §8.

| | |
|---|---|
| Validation rules | **52** |
| Rules with automatic repairs | **24** |
| Enabled by default | **29** (23 are opt-in) |
| Target-system templates | **5** |
| Tests passing | **1,469**, zero skipped |
| Platform at 1.0 | **Windows** |

---

## Contents

1. [What it is, and why anyone pays for it](#1-what-it-is-and-why-anyone-pays-for-it)
2. [The complete user journey](#2-the-complete-user-journey)
3. [Architecture](#3-architecture)
4. [The validation engine](#4-the-validation-engine)
5. [Every screen](#5-every-screen)
6. [Live demo walkthrough](#6-live-demo-walkthrough)
7. [Enterprise features](#7-enterprise-features)
8. [The business case](#8-the-business-case)
9. [Selling it](#9-selling-it)
10. [Know your gaps](#10-know-your-gaps)

---

## 1. What it is, and why anyone pays for it

### In plain English

Every business regularly has to move a spreadsheet of data *into* a system — a customer list into
QuickBooks, a staff list into Workday, a product catalogue into Shopify. The spreadsheet is almost
never clean. It has duplicate rows, dates written five different ways, prices with currency
symbols, email addresses with typos, blank cells that should be filled.

When you upload that file, the target system rejects it. Sometimes it rejects the whole file with
one unhelpful error. Sometimes — much worse — it accepts it and quietly stores the wrong data.

**Import Doctor is the step in between.** You open your file in it, it tells you everything wrong
with it in plain language, it offers to fix what can be safely fixed, you check the changes, and
you export a clean file that imports first time.

> **The one-line version:** it's a spell-checker for spreadsheets, aimed at the moment before you
> upload one into a business system.

### The problem, stated precisely

Data migration and routine data entry both fail at the same point: the gap between how humans keep
data (free-text, inconsistent, forgiving) and how systems accept data (typed, constrained,
unforgiving). Today that gap is bridged by a person manually scanning rows in Excel — slow,
unreproducible, and error-prone in exactly the way that matters, because the errors that slip
through are the plausible-looking ones.

### Why a business needs it

- **Failed imports cost hours.** A rejected upload means finding the offending row among
  thousands, fixing it, re-uploading, and hitting the next error. The loop repeats.
- **Bad data that *is* accepted costs more.** A mistyped email means an invoice never arrives. A
  duplicated customer means two account histories. These surface weeks later, as a complaint.
- **The work is invisible and unrepeatable.** When one person cleans a file by hand, nobody can
  review what they changed or repeat it next month.
- **Data cannot always leave the building.** Payroll, patient records, financial ledgers — for
  many teams, uploading to a cloud cleaning service is not an option, legally or contractually.

### Who actually uses it

| User | Their moment of need |
|---|---|
| **Operations / data admin** | Loads supplier, customer or product lists into an ERP every week |
| **HR / payroll officer** | Onboards a batch of staff; national IDs and dates must be exact |
| **Accountant / bookkeeper** | Imports invoices or a customer ledger into accounting software |
| **CRM administrator** | Merges an event or acquisition list without creating duplicates |
| **Migration consultant** | Moves a client between systems; needs an auditable record of changes |

The common thread: **none of them are engineers.** They are competent with Excel and have no
interest in learning a scripting language. That single fact shapes the whole product.

### Why they pay

1. **Time.** Replaces the manual scan-and-fix loop with a review-and-approve loop.
2. **Confidence.** A health score and error count say whether the file is safe to upload *before*
   they upload it.
3. **Auditability.** Every change recorded, reversible, exportable as a report — which matters
   enormously in finance and HR.
4. **Privacy.** The data never leaves the machine. For regulated teams this is the entry ticket.
5. **No learning curve.** Open file, read list, click fix, export.

### The technical description

Import Doctor is an offline-first desktop application built in **Python 3.12** with a **PySide6
(Qt 6 Widgets)** interface, structured as a **hexagonal (ports-and-adapters) architecture**. It
ingests CSV, TSV, Excel (XLSX/XLS), JSON and XML through streaming parsers, holds the data in a
chunked columnar dataset backed by **Apache Arrow**, and runs a registry of **52 deterministic
validation rules** across five evaluation scopes in a single pass.

Rules emit `Issue` objects; **24 of the 52** are paired with a fixer that can propose a concrete
replacement value. Fixes are applied as reversible `FixCommand` objects to an in-memory staging
layer — **the source file is never modified** — producing a full undo/redo history and a
structured diff. Output is written atomically (temp file plus rename) in any supported format.

> **Two engineering commitments worth memorising**
>
> **There is no AI in the engine** (ADR-001). Every result is deterministic: the same file
> produces byte-identical output every time. This is a selling point in regulated industries, not
> a limitation.
>
> **There is no network.** No telemetry, no phone-home, no cloud round-trip. Logs and crash
> reports stay local; licence validation is local.

---

## 2. The complete user journey

What the user does, and what the software does about it.

### 1 — The application launches

`main.py` is the composition root: the single place where concrete implementations are constructed
and injected. It builds every service (import, validation, health, export, duplicates, reports,
templates, sessions, recovery), reads settings from a local JSON config, applies the theme, and
constructs the main window. It then asks the **recovery service** whether the last session ended
cleanly. Landing screen: the **Dashboard**.

### 2 — The user opens a file

Via *Open a file…*, `Ctrl+O`, a recent-files entry, or by dragging the file anywhere onto the
window. Opening does *not* stop to ask about encoding or delimiters — detection is the product's
job. `File → Reopen with import options…` exists for when detection gets it wrong.

### 3 — The format is detected and parsed

A parser is selected by extension and content sniffing. For CSV, the first **256 KB** is sampled
to detect encoding (via `charset-normalizer`), delimiter, quoting and whether row one is a header.
Parsing runs on a **background thread** so the interface never freezes, streaming in chunks of
**65,536 rows**. If the fast path (pyarrow) chokes on a malformed row, it falls back to pandas'
more forgiving reader rather than failing the file.

### 4 — The dataset is held in memory

Columnar, chunked, Arrow-backed. Columns detected as text (IDs with leading zeros, postcodes) are
kept as strings so `0451234` never becomes `451234`. The user lands on the **Data grid**, which is
virtualised — only visible rows are rendered, so a million-row file scrolls smoothly.

### 5 — Validation runs automatically

The rule engine builds an execution plan, then makes **one pass** over the data. Cell, row and
column rules are evaluated chunk-by-chunk as it streams; cross-row and dataset rules fold each
chunk into their own state and report at the end. Issues stream into the interface in batches so
findings appear while the run continues.

### 6 — Issues appear, grouped and ranked

Each issue carries a rule ID, a severity, a location and a plain-English message. Once the run
completes, issues are **grouped**: a large cosmetic group collapses to one expandable summary row,
so 88,926 findings become a readable list. Errors always sort first, and an error group is *never*
collapsed.

### 7 — A health score is computed

Rules are scored per **quality dimension**, weighted, and aggregated into a 0–100 figure with a
band. The band is capped at *Fair* while any error is unresolved — the product will not label a
file "Export-ready" when something in it blocks the import.

### 8 — Fixes are proposed and previewed

Rules with a paired fixer attach a `preview_value` to their issue. *Fix all* computes the combined
changeset and shows a **preview dialog with the affected count** before touching anything. Nothing
is bulk-applied without confirmation.

### 9 — Fixes are applied to staging

Each fix is a reversible `FixCommand` written to an **in-memory staging layer**. The file on disk
is untouched. Validation re-runs automatically, so the issue count and health score move in
response. The **Diff** screen lists every changed cell with its before and after value.

### 10 — Undo and redo

Commands are held on a stack. `Ctrl+Z` reverts the most recent one and re-validates; `Ctrl+Y`
re-applies it. Because every fix knows how to reverse itself, history is exact rather than
reconstructed.

### 11 — Optionally, prepare for a target system

`Tools → Prepare for system…` opens the template picker. Choosing one auto-maps the file's columns
to that system's expected fields, re-validates against that system's rules, and reports readiness.
The **Mapping** screen lets the user correct any mapping by hand.

### 12 — Optionally, find duplicates

`Tools → Find duplicates…` asks *which columns* identify a duplicate — every column ticked by
default. Matching ignores capitalisation and surrounding spaces. Results open in the **Duplicates**
screen, where a survivor is chosen per group and the rest can be dropped as one reversible command.

### 13 — The cleaned file is exported

The user picks a destination and format. Values a spreadsheet would execute as a formula are
neutralised by default, and the completion message says how many cells that affected. Writing is
**atomic** — a temp file in the destination folder, then a rename — so an interrupted export can
never leave a half-written file.

### 14 — A report is generated

`Ctrl+R` writes a Markdown data-quality report: dataset details, per-column fill rates, the health
score and its dimensions, severity counts, and a per-rule summary. This is the artefact that gets
attached to a change ticket or handed to an auditor.

### 15 — The session is saved, or the app closes

`Ctrl+S` writes an `.iddoc` session file — a JSON record of the source reference, parse options,
active schema and the full fix journal. Reopening it restores the working state. On a clean exit
the recovery lock is released; on a crash it is not, which is how the next launch knows to offer a
restore.

---

## 3. Architecture

### The dependency rule

Dependencies point **inward only**. The domain at the centre knows nothing about Qt, pandas,
Arrow, files or networks. Everything it needs from the outside world it declares as a *port* — an
interface — which the infrastructure layer implements. This is enforced automatically: six
import-linter contracts fail the build if any layer reaches the wrong way.

```
┌─────────────────────────────────────────────────────────┐
│ UI — PySide6 widgets                                    │
│ Screens, dialogs, table models, background workers.     │
│ Widgets render and emit intent; no business logic.      │
└───────────────────────┬─────────────────────────────────┘
                        │ depends on
┌───────────────────────▼─────────────────────────────────┐
│ APPLICATION — services & orchestration                  │
│ Import, validation, health, export, duplicates,         │
│ templates, normalization, reporting, sessions,          │
│ recovery, rule config. The rule engine lives here.      │
│ Qt-free, so testable without a display.                 │
└───────────────────────┬─────────────────────────────────┘
                        │ depends on
┌───────────────────────▼─────────────────────────────────┐
│ DOMAIN — the core                                       │
│ Dataset, Issue, Severity, Fix, HealthScore, Schema,     │
│ Template, Session — plus the port interfaces.           │
│ Imports nothing heavy. Pure and deterministic.          │
└───────────────────────▲─────────────────────────────────┘
                        │ implements the ports of
┌───────────────────────┴─────────────────────────────────┐
│ INFRASTRUCTURE — adapters                               │
│ Parsers (CSV, XLSX, XLS, JSON, XML), exporters, the     │
│ Arrow dataset, the 52 rules and their fixers, config    │
│ and session stores, template catalogue, logging.        │
└─────────────────────────────────────────────────────────┘
```

**Why this matters commercially:** it is the reason the product can add a new rule, file format or
target system without destabilising anything else — and the reason it could be ported to macOS or
Linux without rewriting the engine.

### How the pieces communicate

- **Dependency injection** is manual constructor injection, wired in `main.py` and nowhere else.
  No DI framework. To see what the application is made of, you read one file.
- **Concurrency:** the interface runs on the main thread only. Every heavy operation — parsing,
  validating, exporting, deduplicating, reporting — runs on a `QThread` worker managed by a
  `TaskManager`, with cooperative cancellation. Workers never touch widgets; they signal back.
- **Commands:** every mutation is a `FixCommand` with `apply` and `revert`. That single decision
  is what makes undo, redo, the diff view and the audit trail all fall out for free.
- **Plugins:** five extension points published as Python entry points — `importdoctor.rules`,
  `.fixers`, `.parsers`, `.exporters`, `.schemas`. A failing plugin is isolated rather than
  crashing the app, and network access is blocked by default.

### The subsystems

| Subsystem | What it does |
|---|---|
| **Templates** | A target system's expected schema — fields, which are required, their types. Five ship built in. Drives auto-mapping and a readiness verdict. |
| **Normalization** | Canonicalises column *headers* (`first_name` → `First Name`) and fills required defaults. Separate from validation, which cleans *values*. |
| **Duplicate detection** | Groups rows whose chosen key columns match, ignoring case and surrounding whitespace. A survivor is nominated per group; dropping the rest is one reversible command. |
| **Export** | Format-specific writers sharing an atomic-write helper and a formula-safety pass. Can emit a change-log sidecar alongside the data. |
| **Sessions** | An `.iddoc` JSON file holding source reference, parse options, schema and the append-only fix journal. Versioned so the format can evolve. |
| **Recovery** | A lock file plus an append-only NDJSON journal. If the app dies mid-edit, the lock survives and the next launch offers to replay the journal. |
| **Licensing** | Three tiers — Free, Pro, Enterprise — checked locally. No licence server, no activation call. |

---

## 4. The validation engine

The heart of the product. Understand this section and you can answer almost any technical question
you will be asked.

### How rules are discovered

Each rule is a class carrying a `RuleMetadata` block and decorated with `@register.rule`, which
adds it to a central `RuleRegistry` at import time. Third-party rules arrive the same way through
the `importdoctor.rules` entry point. Nothing maintains a hand-written list — adding the file is
enough.

### The five scopes, and when each runs

The engine sorts rules into two phases. **Streaming** rules are evaluated on each chunk as it goes
past. **Finalize** rules fold each chunk into their own accumulated state and report once, after
the last chunk. Both phases share the same single pass over the file.

| Scope | Count | Sees | When | Example |
|---|---|---|---|---|
| `CELL` | 34 | One value, with its row and column | Streaming | Is this a usable email address? |
| `ROW` | 5 | All values in one record | Streaming | Is this entire row blank? |
| `COLUMN` | 7 | One column's values within a chunk | Streaming | Does this column mix numbers and text? |
| `CROSS_ROW` | 4 | Relationships between rows | Finalize | Is this ID used twice? |
| `DATASET` | 2 | The file as a whole | Finalize | Do all rows have the same column count? |

> **The performance trick worth knowing:** a cell rule is asked *once per column* whether it
> applies — not once per cell. On a 44-column file, an email rule answers "this isn't an email
> column" 43 times instead of 43 million times. This is why validating a 168 MB file is measured
> in minutes rather than hours.

### The life cycle of one validation run

1. The registry is filtered to the rules currently **enabled**, with their configured parameters.
2. An execution plan splits them into streaming and finalize groups.
3. For each chunk: streaming rules are offered their work units; finalize rules observe the chunk.
4. Every issue is recorded against its rule's tally — errors, warnings, infos, affected rows.
5. Issues are flushed to the interface in batches of 200 so results appear live.
6. After the last chunk, finalize rules report what they accumulated.
7. A `ValidationReport` is returned: every issue, plus a per-rule summary.
8. The health service converts that summary into a score; the interface groups the issues.

### How a fixer attaches to a rule

Rules and fixers are paired by `rule_id`. A rule that can repair its finding attaches a
`FixSuggestion` containing a `preview_value` — the exact replacement it proposes. Applying it
produces a `FixCommand`.

Whether a rule *should* have a fixer is a deliberate judgement, and the product's most important
discipline:

> **Never invent data**
>
> `validity.phone_format` flags a bad phone number and offers **no fix**, because a correct
> international number cannot be derived without knowing the region — guessing one would silently
> invent a phone number.
>
> The same principle governs email: `alice @@example.com` is repaired, because whitespace around
> the `@` is a formatting slip. But `radia perlman@example.com` is **flagged and left alone** —
> the space could mean `radia.perlman@`, `r.perlman@`, or two columns smeared together, and
> deleting it would produce a deliverable-looking address that belongs to nobody.

### Rule configuration

The **Rule Manager** screen lists all 52 with their category, severity and description. Each can be
switched on or off, and rules exposing parameters can be configured — which columns to check, an
allowed-value list, a min/max range, a regex. Choices persist to the local config and apply to the
next run. 23 rules are off by default because they need configuration to be meaningful (a range
check needs a range) or because they are expensive on large files.

### Adding a new rule

Write a class with metadata and an `evaluate` method, decorate it with `@register.rule`, and ship
unit tests with golden fixtures. If it can repair, add the paired fixer and set `has_fixer=True`.
For a customer-specific rule, the same thing packaged as a plugin — no core changes.

---

## 5. Every screen

Eight screens in a stack, reachable from the View menu or the `Ctrl+Shift+P` command palette, plus
the dialogs that sit over them.

| Screen | Purpose | Key controls | What runs behind it |
|---|---|---|---|
| **Dashboard** | Landing screen. Open a file or resume a recent one. | *Open a file…*, recent list, health panel | Session service supplies recent sources; health panel shows the last score |
| **Data grid** | See the actual data, with problems highlighted in place. | Scroll, select; cells tinted by severity, fixed cells marked | Virtualised table model over the chunked dataset; only visible rows render |
| **Validation** | The working screen. Every issue, searchable and filterable. | Search, Error/Warning/Info filters, *Fix all*, *Ignore*, *Adjust mapping…*, *Export cleaned data…* | Issue model with sorting/filtering proxy; errors first; large groups collapse to one expandable row |
| **Quality** | The verdict. One number, its band, and the counts behind it. | Read-only summary; states why a band was capped | Health service aggregates per-rule scores into weighted dimensions |
| **Diff** | Exactly what changed, before and after. | Table of every edited cell; *Undo*, *Redo* | Reads the changeset from command history; edge whitespace made visible |
| **Mapping** | Match your columns to a target system's fields. | Per-field source dropdown, status column, *Auto-map*, *Clear all*, *Apply & validate* | Template service auto-maps; each edit re-runs preparation and updates readiness |
| **Duplicates** | Review duplicate groups and choose what survives. | Group list, survivor selection, remove-all | Duplicate service groups on chosen key columns; removal is one reversible command |
| **Rules** | Decide what gets checked. | All 52 rules with enable toggles and parameter editors | Rule configuration service persists to local config; applies on next run |

### The dialogs

| Dialog | When it appears | What it offers |
|---|---|---|
| **Import options** | Only on *Reopen with import options…* | Encoding, delimiter, header, trim — each defaulting to auto-detect |
| **Template picker** | `Ctrl+Shift+T` | Target systems grouped by category, searchable |
| **Duplicate key picker** | `Ctrl+D` | Which columns identify a duplicate; all ticked by default |
| **Fix preview** | Before *Fix all* applies | The affected count and proposed changes, to accept or cancel |
| **Export** | After choosing a destination | Format, delimiter, JSON shape, header, change-log, spreadsheet safety |
| **Preferences** | `Ctrl+,` | Theme, UI text size, auto-validate on open, log level |
| **About** | Help menu | Version, privacy statement, licence, EULA, third-party notices |
| **Recovery prompt** | On launch after a crash | Restore the unsaved work, or discard it |

---

## 6. Live demo walkthrough

A real HR file, run through the real application. **Every number here is measured output, not
illustration.** This is the demo to give.

### The file: 10 employees, deliberately messy

Ten rows, ten columns, carrying exactly the faults an HR export carries: national IDs with leading
zeros, three different date formats, salaries with currency symbols and thousands separators, an
impossible date, a malformed email, a spaced email, an inconsistent boolean, and a date decades
out of range.

### What the application reported

| | |
|---|---|
| Issues found | **18** across 10 rows |
| Rules that fired | **8** of 29 enabled |
| Offered a fix | **15** of 18 issues |
| Health | **97**, capped to Fair |

| Severity | Rule | What it caught | Fix offered |
|---|---|---|---|
| ERROR | `validity.date_invalid` | `2019-13-01` — there is no month 13 | None — cannot be guessed |
| ERROR | `validity.date_invalid` | `2020-02-30` — February has no 30th | None — cannot be guessed |
| WARNING | `validity.currency_cleanup` | 8 salaries written as `$92,500.00` | `92500.00` — symbol and separators go, pence stay |
| WARNING | `validity.date_format` | `14/03/2019` and `Jan 5 2020` among ISO dates | `2019-03-14`, `2020-01-05` |
| WARNING | `validity.email_format` | `alan.turing@@example.com` | `alan.turing@example.com` |
| WARNING | `validity.email_format` | `radia perlman@example.com` | **None** — the space is ambiguous |
| WARNING | `validity.number_cleanup` | `1.234,56` — European decimal | `1234.56` |
| WARNING | `whitespace.trim` | `"Grace "` — a trailing space | `Grace` |
| INFO | `casing.email_lowercase` | `GRACE.HOPPER@EXAMPLE.COM` | lowercased, so it matches its duplicates |
| INFO | `validity.date_range_sanity` | `1899-01-01` — outside the expected range | None — flagged for a human |

### The moment that sells the product

> **Say this out loud during a demo:** "Notice it fixed fifteen of these and refused three. It
> won't guess a date that doesn't exist, and it won't invent an email address. A tool that quietly
> makes your data *look* clean is worse than one that tells you the truth."

### Fix all → 15 cells changed

The preview dialog appears with the affected count. On accepting, 15 cells change across 9 rows,
validation re-runs, and the issue count drops from **18 to 3** — the two impossible dates and the
ambiguous email, exactly the three no machine should decide.

### Undo, then redo

One `Ctrl+Z` reverts the most recent fix and the count moves 3 → 4. `Ctrl+Y` puts it back: 4 → 3.
The Diff screen lists each change with its before and after — and shows the invisible ones, so a
trimmed space reads as `Grace·` rather than appearing to have changed nothing.

### Prepare for Workday

Auto-mapping matched **6 of 10** Workday fields with no configuration — employee ID, first name,
last name, email, hire date, department. It left `national_id`, `salary`, `active` and
`manager_email` unmapped and said so, rather than forcing them somewhere wrong. Four Workday fields
had no source: job title, manager, location, employment type.

### Export and report

The cleaned CSV writes atomically. The Markdown report carries dataset details, per-column fill
rates (`manager_email` 80%, `email` 90%), the health score with its dimension breakdown, severity
counts, and every rule that ran with its findings.

> **Demo warning — know this before you're asked**
>
> The file contains two records for Ada Lovelace differing only in employee ID. **Find duplicates
> will not flag them by default**, because it compares every column and the IDs differ. Untick
> `employee_id` in the duplicate picker and it finds them immediately. Demonstrate it that way
> round — it shows the feature working *and* shows you understand your own product.

---

## 7. Enterprise features

| Feature | What it does | Why an enterprise buyer cares |
|---|---|---|
| **Undo / Redo** | Every mutation is a reversible command on a stack | Nobody has to be brave. A wrong bulk action is one keystroke from undone. |
| **Diff** | Cell-level before/after for every change | A reviewer can approve changes without trusting anyone's memory. |
| **Recovery** | Lock file plus append-only journal; replayed on next launch | A crash during a two-hour job doesn't cost two hours. |
| **Sessions** | `.iddoc` files holding source, options and the fix journal | Work can be paused, handed over, or reopened next month. |
| **Health score** | 0–100 across six weighted dimensions, banded | A number for a status report, and a gate: never "Export-ready" with an unresolved error. |
| **Normalization** | Canonical headers and required-field defaults | Files from a dozen sources arrive in one house style. |
| **Target templates** | The receiving system's schema, with required fields | Readiness judged against the system that will actually reject the file. |
| **Auto-mapping** | Matches source columns to target fields | Removes the most tedious and error-prone part of a migration. |
| **Reports** | Markdown data-quality report; optional change-log sidecar | Evidence for audit, a change ticket, or a client deliverable. |
| **Offline mode** | No network at all, by design | Passes review in finance, healthcare, legal and government. |
| **Security** | Source never mutated; atomic writes; formula injection neutralised on export | Cleaning cannot destroy the original, and an exported CSV can't attack Excel. |
| **Privacy** | No telemetry; local logs with redaction; local licence validation | Nothing to disclose in a data-processing agreement. |

### The health score, in detail

Each rule scores by outcome and how much of the file it affected. Rules roll up into six
dimensions, which are weighted and aggregated:

| Dimension | Weight | Rules | Asks |
|---|---|---|---|
| Completeness | 1.5 | 7 | Is anything missing? |
| Validity | 1.5 | 18 | Are values well-formed? |
| Consistency | 1.0 | 17 | Is the same thing written the same way? |
| Accuracy | 1.0 | 6 | Do the values look plausible? |
| Uniqueness | 1.0 | 4 | Is anything recorded twice? |
| Timeliness | 0.5 | **0** | Is the data current? |

> **Know this before a customer notices it:** **no rule currently measures Timeliness**, so that
> dimension always displays N/A and is excluded from the average. It is honest — a dimension with
> nothing to measure reports nothing rather than inventing a score — but if a prospect asks "why is
> one always N/A?", answer it directly rather than being caught out.

Bands: **Good 90–100** · **Fair 70–89** · **Poor 40–69** · **Critical 0–39** — with Good meaning
*export-ready*, and therefore unreachable while any error stands.

---

## 8. The business case

### Industries, in rough order of fit

1. **Accounting & bookkeeping practices** — onboard client ledgers constantly; regulated; already
   pay for tools.
2. **HR & payroll bureaus** — staff data is high-consequence and cannot go to a cloud service.
3. **ERP / CRM implementation consultancies** — migration is their product; an audit trail is
   billable evidence.
4. **Wholesale, distribution, e-commerce** — product catalogues arrive from suppliers in every
   imaginable shape.
5. **Healthcare and government** — the offline guarantee is often the deciding factor.

### The typical customer

A 20–500 person company where one to five people regularly prepare files for a business system.
They are not engineers. They have no data-quality tooling and no budget line for one yet — which
means you are usually selling against *a person and a spreadsheet*, not against a competitor.

### How to talk about savings honestly

> **Do not invent metrics.** You have no measured customer time-savings data. Quoting "saves 10
> hours a week" is a claim you cannot support and a prospect can disprove. Do the arithmetic *with*
> them, using *their* numbers, in front of them. It is more persuasive and it is true.

The four questions to ask:

1. How many files do you prepare a month, and how many rows is a typical one?
2. How long does one take today, end to end, including failed uploads?
3. How often does a bad import reach the live system, and what does fixing that cost?
4. Who does this work, and what is an hour of their time worth?

Their answers give a defensible figure. Then position the price against it — and if the arithmetic
doesn't justify the purchase, say so. You'll close more of the ones that do.

### The competitive landscape

| Tool | What it is | Where Import Doctor wins | Where it doesn't |
|---|---|---|---|
| **Excel** (the real competitor) | Manual inspection and find-replace | Systematic, repeatable, auditable, reversible; catches what the eye skips | Already installed and free; everyone knows it |
| **Power Query** | Transformation engine inside Excel / Power BI | Purpose-built for validation and target-system readiness, not transformation; no formula language to learn; health scoring and reports | Free, Microsoft-backed, far more powerful for reshaping data |
| **OpenRefine** | Free open-source local data-cleaning tool | Guided workflow for non-technical users; target templates; reports; commercial support | Free; stronger clustering and fuzzy matching; huge community |
| **Trifacta / Alteryx** | Enterprise cloud data-preparation platform | Runs offline; a fraction of the cost; no project to deploy it | Far more capable at scale; ML suggestions; pipelines |
| **Talend / Qlik** | Enterprise ETL and data-integration suite | Usable in an afternoon by a non-engineer; no server | Whole-enterprise scope; scheduling, lineage, governance |

### The honest positioning

Import Doctor is not the most powerful tool in this list — it is the one a competent non-engineer
can use unaided, on data that isn't allowed to leave the building, and produce an auditable result.
That is a narrow, real, and currently underserved gap. **Sell into the gap, not against the
giants.**

---

## 9. Selling it

### 30-second pitch

> "You know how every time you upload a spreadsheet into your accounting system, it throws an error
> and you have to hunt for the bad row? Import Doctor is the step before that. Open the file, it
> shows you every problem in plain English, fixes the ones it can fix safely, and gives you a clean
> file that imports first time. It runs entirely on your machine — your data never goes anywhere."

### 2-minute pitch

> "Most businesses move data into systems using spreadsheets, and those spreadsheets are never
> clean. Dates in three formats, prices with currency symbols, duplicate customers, mistyped
> emails. Today someone scans the file by hand in Excel. It's slow, it isn't repeatable, and the
> errors that get through are the plausible ones — the email that's *almost* right, so nobody
> notices until the invoice bounces.
>
> Import Doctor sits in that gap. Open your file and it runs 52 checks and shows you exactly what's
> wrong, where, and why. It offers a fix for the ones that can be fixed safely — and deliberately
> refuses the ones that can't. It won't guess a phone number and it won't invent an email address,
> because a tool that makes bad data *look* clean is worse than no tool.
>
> Everything is reversible: undo any change, see a before-and-after of every cell, export a report
> showing exactly what was altered. You can point it at your target system — QuickBooks, HubSpot,
> Salesforce, Workday, Shopify — and it tells you whether the file is ready for that specific
> system.
>
> And it's completely offline. No cloud, no telemetry, no account. For anyone handling payroll or
> patient or financial data, that's usually the deciding factor."

### 10-minute demo running order

| # | Step | Time | Note |
|---|---|---|---|
| 1 | Open the messy file | 30s | Drag it in. Parses and validates immediately, no setup. |
| 2 | Read the issue list | 90s | Errors first. Read one message aloud — it's a sentence, not an error code. |
| 3 | Show the data grid | 60s | Problems highlighted in the actual cells. |
| 4 | **Fix all** | 2m | Show preview and affected count first. Apply. 18 issues become 3. **Then explain the three it refused.** This is the pivotal moment. |
| 5 | Undo, then redo | 60s | Nothing is irreversible. |
| 6 | Show the diff | 60s | Every changed cell, before and after. |
| 7 | Prepare for their system | 2m | Pick the template; auto-mapping does most of it; readiness stated in terms of *their* system. |
| 8 | Export and report | 60s | Clean file plus the audit artefact. |
| 9 | Close on privacy | 30s | "Everything you just watched happened on this laptop. Nothing left it." |

### Questions you will be asked

**Does my data go to the cloud?**
No. There is no network capability in the product at all — no telemetry, no account, no licence
server. You can run it on a machine with the network cable pulled out.

**Does it use AI?**
Deliberately not. The engine is fully deterministic — the same file produces the same result every
time, and every change can be traced to a named rule. In regulated work that's a requirement, not a
limitation.

**What if it fixes something wrongly?**
Every change is reversible, previewed before bulk application, and listed cell-by-cell in the diff.
And the source file is never modified — it's read once and left alone.

**How big a file can it handle?**
It streams in chunks rather than loading the file whole, and the grid only renders visible rows.
Files in the hundreds of megabytes have been profiled. For a specific number on *your* file, let's
test it — I'd rather measure than guess.

**Can it handle our custom validation rules?**
Yes — rules are a plugin point. A rule specific to your business can be added without modifying the
product, and it appears in the Rule Manager like any other.

**What systems can it prepare files for?**
Five ship built in: QuickBooks Online, HubSpot, Salesforce, Workday and Shopify. Target schemas are
also a plugin point, so yours can be added.

**Does it work on Mac?**
Version 1.0 is Windows. macOS and Linux are on the roadmap and the architecture already supports
them — but I'm not going to sell you something I haven't shipped.

### Objections, and honest handling

**"We already do this in Excel."**
Agree first — Excel is genuinely capable. Then move to what it can't do: repeat the same checks
reliably next month, prove what was changed, or catch the plausible-looking error. Ask what a bad
import has cost them in the last year.

**"OpenRefine is free."**
It is, and it's good. It's also built for people comfortable with faceting and transformation
expressions. Ask who would be doing this work. If it's an engineer, OpenRefine may genuinely be the
better answer — say so. If it's an operations manager, that gap is the entire product.

**"It's too expensive."**
Don't discount reflexively. Do the arithmetic above with their numbers. If it doesn't clear the
bar, it doesn't — and you've earned credibility for the next conversation.

**"Windows shows a security warning when I install it."**
Answer directly: the installer isn't code-signed yet, and Windows warns about any unsigned
application. It's a certificate purchase, not a product defect, and it's being resolved. **Fix this
before you sell at volume** — it will cost you deals and support time.

### Your five real advantages

1. **Fully offline** — the qualifier that removes competitors from regulated deals.
2. **Deterministic and auditable** — no AI, every change traceable and reversible.
3. **Built for non-engineers** — no expressions, no pipelines, no training course.
4. **Target-system aware** — readiness judged against the system that will actually reject the file.
5. **Refuses to guess** — the discipline that makes the fixes it *does* make trustworthy.

---

## 10. Know your gaps

Everything above is what the product does. This is what it doesn't — learn this list as carefully
as the features, because a prospect will find it.

| Gap | Reality | What to say |
|---|---|---|
| **Not code-signed** | Windows SmartScreen warns on install, defaulting to "Don't run" | The one thing to fix before selling at volume. It's a certificate purchase. |
| **Windows only** | macOS and Linux build scripts exist but have never been run | "Version 1.0 is Windows; the others are roadmap." Never imply otherwise. |
| **Duplicates are exact, not fuzzy** | Case and surrounding spaces ignored; punctuation is not. `Acme Corp` ≠ `Acme Corp.` | Demonstrate the column picker — choosing the right key column is the answer. |
| **Date rules key off column names** | A date column named `period_3` gets no date checks | Rules can be pointed at any column by hand in the Rule Manager. |
| **Timeliness always N/A** | No rule currently measures it | Explain it as honest reporting of an unmeasured dimension. |
| **Accounting negatives** | `(750.00)` passes through untouched — no rule covers it | Known gap. A strong candidate for the first customer-driven rule. |
| **One file at a time** | No batch processing or scheduling | Positions honestly against ETL tools, which is a different product. |
| **Legal texts unreviewed** | EULA and privacy policy drafted but not seen by a solicitor; governing law blank | Resolve before the first paid sale, not after. |

> **The principle underneath all of this:** the product's core discipline is that it refuses to
> guess — it would rather tell you it can't fix something than invent a plausible answer. Sell it
> the same way. A salesperson who names the product's limits before the customer finds them is
> trusted on everything else they say.

---

*Written from the Import Doctor codebase at v0.9.0-beta. Rule counts, scope distribution, dimension
weights, template list and demo figures are read from source or measured from real runs. Business
figures are deliberately absent — calculate those with the customer.*
