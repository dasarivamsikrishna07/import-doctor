# Release Challenge — an adversarial review of Import Doctor v0.9.0-beta

**Brief:** try to reject this product before release. Written after actually running the
application and feeding it 34 files built to break it — not from reading the code.

**Verdict: do not release 1.0 today.** One defect alone disqualifies it, and it is the worst
possible defect for this particular product. Details in §1 and §8.

---

## 1. The finding that stops the release

### CRITICAL — the parser silently loses rows and reports that it lost nothing

**Input** (`unbalanced_quotes.csv`) — two data rows, one stray quote:

```
id,name
1,"Ada Lovelace
2,Grace
```

**What Import Doctor produced:**

```
columns : ['id', 'name']
rows    : 1
row 0   : [1, 'Ada Lovelace\n2,Grace\n']
stats   : emitted=1 skipped=0
```

Grace's record is gone. It was absorbed into Ada's name field. And `rows_skipped` reports **0** —
the software does not merely lose the row, it actively reports that no rows were lost.

**Why this is disqualifying rather than merely bad.** Import Doctor's entire proposition is
"trust us with your data, we will tell you what's wrong with it." A tool that silently discards a
customer record while displaying a clean bill of health is worse than no tool at all. The user
exports the file, imports 4,999 of 5,000 contacts, and discovers the loss weeks later — if ever.

One stray quotation mark in a free-text notes field is not an exotic edge case. It is Tuesday.

**Compounding it:** `rows_skipped` is surfaced **only in the Markdown report** — never in the
application interface. A user who never exports a report has no channel through which this could
ever be communicated, even if the number were correct.

**Required before release.** Two things, in order:

1. Row-count integrity must be verified and surfaced. After parsing, the emitted row count must
   be reconciled against the source, and any discrepancy shown prominently in the interface — not
   buried in an optional report.
2. Malformed quoting must be detected and reported, not silently absorbed.

*Estimated effort: 2–4 days including tests.*

---

## 2. Phase 4 — results of trying to break it

34 adversarial files through the real import and validation path.

| Verdict | Count | Assessment |
|---|---|---|
| Refused with a clear, typed message | 4 | Correct behaviour |
| Opened and handled correctly | 22 | Genuinely robust |
| **Opened and silently produced wrong data** | **7** | **The problem** |
| **Raw unhandled crash** | **1** | **Violates the project's own rules** |

### What it handles genuinely well

- **Encodings.** UTF-8, UTF-8 BOM, UTF-16LE, UTF-16 BOM, Latin-1, CP1252 smart quotes — all
  detected and decoded correctly with no user intervention. This is better than Excel.
- **Duplicate headers.** `id,name,name,email,email` became `id, name, name_2, email, email_2` —
  no collision, no data loss, and `structure.duplicate_header` flagged it.
- **Blank headers**, whitespace-padded headers, single-column files, headers-only files,
  embedded newlines, escaped quotes, `NUL` bytes, a 2 MB single cell, and a 2,000-column file all
  handled without complaint. The 2 MB cell parsed in 1.9 s; 2,000 columns in 0.7 s.
- **Corrupt binaries refused properly.** A corrupt `.xlsx`, a truncated `.xlsx`, malformed JSON
  and malformed XML each produced a typed `ParseError` with a sentence a human can read: *"The
  file could not be opened as an Excel workbook."*

### CRITICAL — raw exception reaches the user

`only_newlines.csv` (a file containing only blank lines) raises `pandas.errors.EmptyDataError`
straight out of the service. The project's own rule 14 requires typed exceptions at the service
boundary and no raw stack traces to users. *Effort: 1 hour.*

### HIGH — mixed delimiters destroy the header row

```
Input   : id,name,email          Output columns: ['id,name,email', 'column_2', 'column_3']
          1;Ada;a@b.com
```

The delimiter sniffer chose `;` from the body, so the comma-delimited header became a single
column *named* `id,name,email`, and the real columns got invented names. The values survive; the
schema is destroyed. No warning. *Effort: 1–2 days.*

### HIGH — ragged rows silently widen the table

A 3-column header with one 5-field row produced five columns — `column_4` and `column_5` invented,
every other row padded with nulls. The rule that would catch this, `structure.column_count`, is
**off by default** (one of 23 opt-in rules), so nothing tells the user their file is malformed.
*Effort: 2 hours to enable and verify; the rule already exists.*

### HIGH — non-text files are accepted as data

- 4 KB of raw binary → "8 rows × 2 columns", 12 validation issues raised against garbage.
- A PDF header → "3 rows × 1 column", and the encoding detector confidently reported **big5**.
- An HTML document → "0 rows × 1 column".

There is no "does this look like text at all?" gate. *Effort: 4 hours.*

### MEDIUM — empty results are unexplained

`empty.csv` and a JSON object that isn't an array both yield 0 rows, 0 columns, no error, no
message. The user sees an empty grid and must guess why. *Effort: 3 hours.*

---

## 3. Phase 1 & 2 — first-time use, and feature coverage

### Confirmed working

Import, validation, fix/undo/redo, diff, templates, auto-mapping, manual mapping, duplicates with
column selection, rule manager, health dashboard, reports, sessions (round-tripped 10 rows and 18
issues with no drift), export in five formats, preferences, recent files, drag-and-drop, and the
`Ctrl+Shift+P` command palette.

### MEDIUM — four screens have no empty state

Validation, Quality, Mapping and Rule Manager render blank when no file is open. A first-time user
exploring the View menu before opening anything sees empty screens with no explanation of what
belongs there. The Dashboard, Data grid, Diff and Duplicates screens *do* have empty-state text —
so the gap is inconsistency, not oversight. *Effort: 4 hours.*

### MEDIUM — no keyboard shortcut for search

Twelve shortcuts exist (`Ctrl+O/S/E/R/D/Z/Y/Q/,`, `Ctrl+Shift+O/T`, `Ctrl+/`). There is no
`Ctrl+F` to focus the issue search box — the single most-used control on the busiest screen — and
no `F1` for help. *Effort: 1 hour.*

### LOW — terminology is inconsistent in one place

The application says "issues" throughout, but the health dashboard says "blockers" and the report
says "failures" for the same concept. Pick one. *Effort: 2 hours.*

---

## 4. Phase 3 — would each customer buy, trust, understand, recommend?

| Persona | Buy? | Trust? | Understand? | Recommend? | The blocker |
|---|---|---|---|---|---|
| **HR Manager** | Yes | **No** | Yes | Not yet | Silent row loss on a staff list is a disciplinary incident |
| **Payroll Officer** | Yes | **No** | Yes | No | Same, with legal consequences |
| **ERP Consultant** | **Yes** | Yes | Yes | **Yes** | Best fit in the list — audit trail is billable evidence |
| **Accountant** | Yes | Partly | Yes | Maybe | `(750.00)` accounting negatives unhandled; a real gap for this buyer |
| **CRM Administrator** | Yes | Yes | Yes | Yes | Needs the duplicate column-picker explained, or concludes it doesn't work |
| **Shopify Owner** | Maybe | Yes | Yes | Maybe | Wants bulk/scheduled runs; one file at a time is limiting |
| **Operations Manager** | **Yes** | Yes | **Yes** | Yes | The core persona. Product fits well |
| **Government Employee** | Yes | Yes | Yes | Yes | Offline is decisive — **but unsigned binaries will fail IT review** |
| **Healthcare Admin** | Yes | Yes | Yes | Yes | Same: offline wins, unsigned installer loses |

**The pattern:** the product is *understood* by everyone — the UX succeeds. It is not *trusted* by
the two personas whose data matters most, for one reason, and it cannot be *deployed* by the two
personas who most want it, for a different reason.

---

## 5. Phase 5 — professional review

| Area | Grade | Assessment |
|---|---|---|
| **Architecture** | A | Genuinely excellent. Hexagonal, enforced by six import-linter contracts, domain free of heavy dependencies. Extensible without core changes. |
| **Validation engine** | A− | 52 rules, five scopes, single pass, deterministic. Column-level pruning is a real optimisation. Docked for name-based date detection. |
| **Repair quality** | A | The refusal discipline is the product's best feature. It will not invent an email or a phone number. Rare and valuable. |
| **Testing** | A− | 1,469 tests, zero skipped, all gates green. Docked because parser edge cases were clearly under-tested — I found the row-loss bug in 20 minutes. |
| **Privacy** | A | No network, no telemetry, local licence validation. Defensible in a procurement review. |
| **Security** | B+ | Source never mutated, atomic writes, formula injection neutralised. Docked for accepting arbitrary binary as data. |
| **Reliability** | **D** | One raw crash, seven silent-corruption paths. This is the weak layer. |
| **UI** | B+ | Clean, consistent, professional. Errors sort first, groups collapse sensibly, diff shows invisible whitespace. |
| **UX** | B | Strong core workflow. Docked for missing empty states and no search shortcut. |
| **Performance** | B+ | Streaming, chunked, virtualised. 2,000 columns in 0.7 s. Large-file numbers exist but need re-measuring before being quoted. |
| **Reports** | B+ | Comprehensive and internally consistent. |
| **Error handling** | **C−** | Typed errors where they exist are excellent. But raw pandas exceptions leak, and silent corruption is error handling that never happened. |
| **Documentation** | A− | 40+ specs, kept in sync with code, spec-before-code discipline visible. |
| **Installer** | B | Builds, installs, runs, uninstalls cleanly — verified. Not signed. |
| **Licensing** | C | Three tiers exist in code with no enforcement, no trial mechanism, no key generation, no purchase flow. |
| **Accessibility** | **C** | Accessible names and status tips exist and are tested. Nothing verifies keyboard-only navigation, focus visibility, contrast ratios, or screen-reader announcement of dynamic content. The font-scale setting only started working this week. |

---

## 6. Phase 6 — the four hats

### As an investor: **not yet, but I'd take the follow-up meeting**

What I like: a real, specific, underserved problem; a genuinely good engineer's product with
architecture that will not collapse under feature growth; a defensible wedge in offline +
auditable + non-technical; and unusual intellectual honesty — the product refuses to guess, and
the team documents its own gaps.

What stops me writing a cheque today: **zero customers, zero revenue, zero usage data.** Every
claim about value is theoretical. There is no trial mechanism, no purchase flow, and no licence
enforcement — so there is no way to acquire a customer even if one wanted to buy. The market is
also structurally hard: your main competitor is free and already installed.

**What I'd want to see:** ten paying customers, or fifty trial users with retention data. Come
back then.

### As a customer: **I'd trial it, and I would not deploy it**

The workflow is immediately understandable and the refusal discipline earns trust fast. But I
would run my own file through it, notice the row count didn't match, and stop. And my IT
department would reject an unsigned installer before I got that far.

### As a competitor: **here's exactly how I'd attack you**

1. **"It loses your data."** One reproduction of the quote bug in a bake-off ends the evaluation.
   This is the attack, and it works on the first try.
2. **"Windows only"** — I take every Mac-based agency and consultancy by default.
3. **"It can't find real duplicates"** — I demo `Acme Corp` vs `Acme Corp.` and it fails. Fuzzy
   matching is table stakes in this category and you don't have it.
4. **"OpenRefine is free and does more"** — I don't even need to be better, just cheaper.
5. **"No batch, no scheduling, no API"** — I take every customer above 20 files a month.
6. **"Unsigned"** — I let Windows deliver this attack for me, at install time.

### As a reviewer: **6.5 / 10**

An impressively engineered product with a genuine point of view, held back by a reliability layer
that hasn't caught up with the rest of it. The engine deserves 8. The parser deserves 4. Would
re-review after the data-integrity work — the ceiling here is high.

---

## 7. Phase 7 — every issue, ranked

### Critical — must fix before any paid release

| # | Issue | Effort |
|---|---|---|
| C1 | Silent row loss on malformed quoting; `rows_skipped` reports 0 while a row is lost | 2–4 days |
| C2 | Row-count integrity never surfaced in the interface (report only) | 1 day |
| C3 | Raw `pandas.errors.EmptyDataError` reaches the user | 1 hour |
| C4 | Installer not code-signed — SmartScreen defaults to "Don't run" | Purchase + 1 day |
| C5 | EULA and privacy policy unreviewed; governing law blank | Solicitor, 1–2 weeks elapsed |
| C6 | No trial, no licence enforcement, no purchase flow — the product cannot be sold | 1–2 weeks |

### High — fix before selling at volume

| # | Issue | Effort |
|---|---|---|
| H1 | Mixed delimiters destroy the header row | 1–2 days |
| H2 | Ragged rows silently widen the table; `structure.column_count` off by default | 2 hours |
| H3 | Binary and non-text files accepted as data | 4 hours |
| H4 | No fuzzy duplicate matching (`Acme Corp` ≠ `Acme Corp.`) | 1–2 weeks |
| H5 | Accounting negatives `(750.00)` unhandled — hurts a target persona | 1 day |

### Medium — fix in the first patch release

| # | Issue | Effort |
|---|---|---|
| M1 | Four screens have no empty state | 4 hours |
| M2 | Empty or non-tabular results unexplained | 3 hours |
| M3 | No `Ctrl+F`; no `F1` | 1 hour |
| M4 | Accessibility unverified beyond naming | 3–5 days |
| M5 | Date rules key off column names; `period_3` gets no checks | 3–5 days |
| M6 | Timeliness dimension always N/A — no rule measures it | 2 days |
| M7 | Large-file performance figures need re-measuring before being quoted | 1 day |

### Low — after 1.0

| # | Issue | Effort |
|---|---|---|
| L1 | Terminology drift: issues / blockers / failures | 2 hours |
| L2 | macOS and Linux builds never executed | 2–3 days each |
| L3 | No batch processing or scheduling | 2–4 weeks |
| L4 | ~90 MB of validation memory unattributed | 2 days |

**Critical path to a sellable 1.0: roughly 3–4 weeks of engineering, plus solicitor lead time
running in parallel.** The dominant item is not code — it is C5 and C6, the commercial plumbing.

---

## 8. Phase 8 — would I release this today?

# No.

Not because the product is bad — it isn't, and the architecture is better than most commercial
software I have reviewed. I would refuse because of **C1**.

Everything Import Doctor sells rests on one promise: *we will tell you the truth about your data.*
A parser that discards a customer record and then reports that nothing was discarded doesn't just
break that promise, it inverts it. The product would be actively more dangerous than the manual
Excel process it replaces, because the manual process doesn't come with a reassuring health score.

You will not get a second evaluation from a customer who finds that bug.

### What must be complete before release

**Non-negotiable, in order:**

1. **C1 + C2 — data integrity.** Reconcile row counts after parsing. Detect malformed quoting.
   Surface any discrepancy prominently in the interface. Then build a proper parser fuzzing suite
   — the 34-file set used for this review is a starting point and should live in the repo.
2. **C3** — no raw exceptions at the boundary. One hour.
3. **H1, H2, H3** — the remaining silent-corruption paths. Roughly three days combined.
4. **C4** — buy the code-signing certificate. Nothing else in this list matters if IT blocks the
   install.
5. **C5** — solicitor review. Start this now; it runs in parallel and has the longest lead time.
6. **C6** — a trial mechanism and a way to take money. Today the product cannot be purchased.

**Explicitly *not* required for 1.0:** fuzzy matching, macOS/Linux, batch processing,
content-based date detection, the Timeliness dimension. All are real gaps. None is a reason to
delay — they are 1.1.

### The one thing I would change about how you're working

You have been fixing defects found by *reading* code and by *using* the application. Both found
real problems. But the bug that stops this release was found in twenty minutes by feeding the
parser deliberately broken files — a technique not yet applied anywhere in a 1,469-test suite.

The parser is the product's trust boundary. It is the least-tested layer and the one where failure
is silent. Fix that asymmetry before 1.0, not after.

### And when it is fixed

Sell it to ERP and CRM implementation consultancies first. They have the most files, the most pain,
the clearest audit requirement, and they will forgive a young product's gaps in exchange for the
change-log evidence they can bill for. They also talk to each other, which is how a product with no
marketing budget finds its next ten customers.

---

*Review conducted against v0.9.0-beta on Windows 11. 34 adversarial files, the real import and
validation services, and the built installer. Every defect cited was reproduced, not inferred.*
