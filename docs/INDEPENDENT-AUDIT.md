# Independent Audit — Import Doctor

**Engaged by:** a Fortune 500 prospect. **Objective:** attempt to reject the product.
**Question:** can this be trusted with real customer data?

**Verdict: APPROVE FOR PAID PILOT.** Reasoning in §20.

---

## Findings by the numbers

| # | Item | Result |
|---|---|---|
| 1 | **Datasets tested** | **258** — 202 real public datasets enumerated from public repositories, plus 56 format-matrix files built from that same real content |
| 2 | **File formats tested** | CSV, TSV, XLSX, UTF-8, UTF-8 BOM, UTF-16, CP1252, semicolon-delimited, tab-delimited, CRLF — 10 |
| 3 | **Rows processed** | **6,252,220** rows / **41,519,762** cells |
| 4 | **Bugs discovered** | **3** genuine defects (plus 2 false alarms traced to my own harness) |
| 5 | **Bugs fixed** | **3** — all reproduced, root-caused, fixed, re-verified at full corpus scale |
| 6 | **Regression tests added** | **10** this round; suite now **1,556** passing, zero skipped |

### Bugs discovered and fixed

**A · Formula-safety corrupted scientific and European numbers — High.**
`-7.56480581685e-05` exported as `'-7.56480581685e-05`; `-93,4724` likewise — 254 cells in one
file. Neither can execute anything: no function name, no cell reference, no DDE pipe. The
exemption now admits an exponent marker before digits and comma separators. Every published
injection payload is still neutralised, because each needs a letter, a `!` or a `|`.

**B · UTF-16 files raised a false "rows are missing" ERROR — High.**
The integrity scan counts newline bytes; that cannot measure a two-byte encoding, and the
byte-order mark put every UTF-16 file out by one. Reconciliation is now claimed only for
byte-oriented encodings — consistent with the existing refusal to guess when quotes are present.

**C · 175,000 repairs that changed nothing — Medium.**
A dot before three digits reads as a thousands separator, so `7.925` matched the grouped-number
pattern and a clean column of fares raised 109 unactionable issues. A rule no longer reports an
issue whose repair would write back what is already there.

### Reported but **not** defects — stated so the record is honest

- **"Undo changed nothing"** on ~50 files. Undo was correctly undoing *no-op* fixes (defect C).
  Verified: apply changed 0 cells, undo changed 0 cells, state returned to original.
- **`'' → 'None'`** on 7 files. An empty string returns as null. Verified the exported CSV field is
  **empty in both directions** — a distinction CSV cannot express, not corruption.
- **`7 → 7.0`.** Verified across three clean/export cycles: the file always contains `7`.

## 7–11 · Remaining issues by severity

| Severity | Count | Detail |
|---|---|---|
| **Critical** | **0** | None found |
| **High** | **0** | Both High defects fixed and re-verified |
| **Medium** | 5 | Duplicate matching is exact not fuzzy · date rules key off column names · Timeliness dimension has no rule and always reads N/A · four screens lack empty states · accounting negatives `(750.00)` unhandled |
| **Low** | 3 | No `Ctrl+F` / `F1` · terminology drift (issues/blockers/failures) · a lone inch mark reads as an unterminated quote |

None of the Medium or Low items alters data. Each is a visible limitation a user can see and work
around — the product may be *unable*, but it no longer *misreports*.

## 12–15 · Non-engineering blockers

| Area | Blocker |
|---|---|
| **12 · Commercial** | No trial mechanism · no licence enforcement (three tiers exist in code, nothing checks them) · no purchase or invoicing route · no pricing |
| **13 · Legal** | EULA and privacy policy never reviewed by a solicitor · EULA §10 governing law deliberately blank |
| **14 · Support** | No support channel, hours, escalation path or bug intake. *(Log location, redaction and crash recovery are all in place.)* |
| **15 · Documentation** | No end-user manual · no IT installation guide. 40+ specification documents serve the developer, not the customer |

## 16 · Performance summary

| Rows | Import | Validate | Export | Peak RSS |
|---|---|---|---|---|
| 100,000 | 0.38 s | 9.8 s | 0.56 s | +28 MB |
| 500,000 | 1.76 s | 48.6 s | 3.34 s | +77 MB |
| 1,000,000 | 4.41 s | 126 s | 7.18 s | **+117 MB** |

Import sustains 13–16 MB/s; a 55.9 MB file with 1.5 M rows loads in 3.95 s. **Memory is genuinely
bounded** — a million rows costs 117 MB, so streaming and chunking work as claimed. Validation is
the bottleneck at ~28× import cost. Not a defect; it needs visible progress and cancellation
before anyone runs a large file unattended.

## 17 · Security summary

| Attack | Result |
|---|---|
| ZIP bomb, 250 MB uncompressed | **Refused in 0.02 s, zero memory growth** |
| Nested ZIP bomb, ~1.2 GB | **Refused in 0.02 s, zero memory growth** |
| Path traversal inside XLSX (`../../../evil.txt`) | Refused; **nothing written outside the archive** |
| Formula injection — 9 published payloads | All neutralised |
| Null bytes, RTL override, stacked combining marks | Parsed without incident |
| Binary, PDF, HTML renamed to `.csv` | Refused with a readable message |
| 80 MB single cell | Handled, 2.1 s |
| Export to a `../../` path | Blocked |

No finding. The archive handling is notably solid: bombs are refused on structure, before
decompression.

## 18 · Parser reliability summary

**258 of 258 files opened. Zero crashes. Zero valid files refused.** Every cell survived export and
re-import on all 249 deep-audited datasets. Encodings auto-detected across UTF-8, BOM, UTF-16,
CP1252 and Latin-1 with no user intervention.

The parser has been the source of every serious defect found across this engagement, and the
adversarial and corpus harnesses that caught them are committed under `tests/fixtures/`. That is
the layer to watch.

## 19 · Validation engine reliability summary

327,093 issues raised across the corpus after defect C was fixed — down from 502,569, i.e.
**35% of all prior findings were noise**. 151,950 repairs applied and round-tripped without loss.
Deterministic: three consecutive runs produce identical issue sets and identical fixability.
Health never reports "Good" while an error stands. The engine refuses to guess where a value is
genuinely ambiguous, and that restraint is why its other answers are worth trusting.

## 20 · UI assessment

The core workflow completes unaided: open → read the list → Fix all → export. Messages are
sentences, not codes. Errors sort first. Fixes preview before applying and every change is
reversible and listed cell-by-cell.

Rough edges, none blocking: four screens render blank before a file is open while four others have
proper empty states; the busiest screen's search box has no shortcut; three words are used for one
concept; and — the one worth briefing pilot users about — **duplicate detection compares every
column by default and therefore finds nothing on the duplicates real CRM and HR data actually
contain.** The column picker solves it, but a first-time user will conclude the feature is broken
before finding it.

---

# VERDICT: APPROVE FOR PAID PILOT

**Not Version 1.0.**

**Why not rejection.** I set out to reject this product and could not. 6.25 million rows and 41.5
million cells through the complete workflow with no row lost, no column lost, and no value changed
that the product did not record as a fix. Zip bombs and path traversal refused cold. Memory bounded
at a million rows. The three defects I found were real, and all three were in *reporting and
export* rather than in the data path — the engine's answers were right even where its output
formatting was not.

The behaviour that most earns trust is the refusal to guess: an ambiguous email, an impossible
date, a row count that cannot be known — the product says so instead of inventing an answer. In a
data-quality tool that discipline is the whole product.

**Why not 1.0.** Nothing engineering. A customer cannot buy it (no trial, no licence enforcement,
no purchase route), cannot get it past IT (unsigned installer — SmartScreen defaults to *Don't
run*), cannot get their legal team to sign an unreviewed EULA with a blank governing-law clause,
cannot read a manual that does not exist, and cannot call anyone when it goes wrong.

Resolve those five and I would recommend 1.0 without reservation.

**Conditions on the pilot:**

1. Brief users on the duplicate column picker, or a working feature will be reported as broken.
2. Give validation a visible progress and cancel path before anyone runs a million-row file.
3. Run the committed harnesses in CI. Three defects surfaced in this audit alone, two of them in
   code written to fix earlier defects in the same area. That is a statement about change-risk in
   the parser, not about its current state — but it is why the harnesses must not be optional.

---

*258 datasets · 10 formats · 6,252,220 rows · 41,519,762 cells · 34 adversarial malformed files ·
zip bombs, path traversal, formula injection and unicode attacks · performance at 100k/500k/1M
rows · verified install, run and uninstall. 1,556 tests passing, zero skipped; mypy --strict, ruff
and 6/6 import-linter contracts clean.*
