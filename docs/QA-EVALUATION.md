# QA Evaluation — Import Doctor v0.9.0-beta

**Perspective:** QA Lead at a company evaluating the product for purchase. Objective: reject it.

**Verdict: approve for a limited enterprise pilot, with conditions.** §6.

---

## 0. A limitation of this evaluation, stated first

The brief was to download 10–15 real public datasets. **The evaluation machine has no network
access** — every outbound request times out, including `example.com` — and no dataset libraries are
installed. I could not download anything, and I have not pretended otherwise.

What was tested instead:

- **15 reconstructed datasets** following the *published column schemas* of real sources (UK
  government spend over £25k, NHS-style appointment registers, HubSpot contact exports, Shopify
  product exports, Workday staff lists, school census), carrying the formatting hazards those
  sources genuinely carry: byte-order marks, CP1252 punctuation from Excel, £/€ symbols,
  dd/mm/yyyy dates, commas inside quoted addresses, HTML with embedded newlines, trailing blanks.
- **2 genuinely external files** — numpy's shipped test vectors (2,428 rows), written by people
  with no knowledge of this product.
- **Real `.xlsx` workbooks** generated through openpyxl, not renamed CSVs.

**What this proves:** parser and validator behaviour on realistic data shapes, and export fidelity.
**What it does not prove:** behaviour against the specific idiosyncrasies of any one published
file. A pilot with the customer's own data remains necessary — that is a condition in §6.

---

## 1. Datasets tested

| # | Dataset | Domain | Format | Shape | Hazard under test |
|---|---|---|---|---|---|
| 01 | Workday staff list | HR | CSV | 5×9 | Accented and apostrophe names |
| 02 | Payroll | HR | CSV (CP1252) | 3×7 | £ amounts, NI numbers, dd/mm/yyyy |
| 03 | HubSpot contacts | CRM | CSV (UTF-8 BOM) | 4×10 | BOM, commas inside quoted addresses, international phones |
| 04 | Invoice ledger | Accounting | CSV | 4×9 | European decimals, accounting negatives, JPY |
| 05 | Spend over £25k | Government | CSV | 4×7 | Transaction references, £ amounts, UK dates |
| 06 | Appointment register | Healthcare | CSV | 5×7 | NHS-number spacing, leap-year DOB |
| 07 | Shopify products | eCommerce | CSV | 3×10 | HTML bodies with embedded newlines, tag lists |
| 08 | School census | Education | CSV | 4×8 | Quoted names with apostrophes, percentages |
| 09 | Staff list | HR | CSV | 2×3 | Trailing blank lines |
| 10 | Account list | CRM | CSV | 4×4 | Duplicates differing only by id and case |
| 11 | Journal | Accounting | CSV (CRLF) | 3×3 | Windows line endings, negative amounts |
| 12 | German ledger | Accounting | CSV (CP1252) | 3×4 | Semicolon delimiter, `1.234,56`, `05.01.2026` |
| 13 | Staff | HR | **XLSX** | 3×5 | Real Excel workbook |
| 14 | Orders | eCommerce | **XLSX** | 4×6 | Numeric and currency cells |
| 15 | Referrals | Healthcare | **XLSX** | 3×5 | Identifier columns |
| 16 | numpy PCG64 vectors | *External* | CSV | **1000×2** | Hex values, no header semantics |
| 17 | numpy arcsin set | *External* | CSV | **1428×4** | Scientific notation, 4 columns |

**17 datasets · 2,478 rows · 7 domains · CSV, CSV+BOM, CRLF, CP1252, semicolon-delimited, XLSX.**

## 2. Method — per dataset

Open → record every reader finding → verify row and column counts against recorded ground truth →
validate and record every issue by severity → export to CSV → **re-import the export and compare
every cell against what was first read**. Any cell altered without a recorded fix is a defect.

---

## 3. Defects found

### DEFECT 1 — Reference numbers destroyed as currency · **Critical**

**Found on:** 05 (government spend).
**Reproducer:** a cell containing `GDS0012345` in any column.

```
validity.currency_cleanup   value='GDS0012345'   proposes -> '12345'
validity.currency_cleanup   value='DFE0098765'   proposes -> '98765'
```

**Root cause:** `_CURRENCY_CODE = re.compile(r"^[A-Z]{3}\s*[\d(]")` — *any* three capitals followed
by a digit counted as a currency code. Confirmed to also match `NHS0001`, `ORD1234`, `ABC123`.

**Impact:** the transaction reference is the primary key of every government spend publication.
Clicking **Fix all** would rewrite every one, losing both the department prefix and the leading
zeros — silently, as a "fix". The same false positive covers order numbers, patient identifiers and
SKUs across every domain the product targets.

**Fix:** the rule now checks an actual ISO 4217 code list, and rejects a leading zero in the amount
because nobody writes fifty euros as `EUR 0050`.

**Tests:** 7 identifier forms must be ignored; 4 genuine `USD 100` / `GBP1000` forms must still be
caught.

### DEFECT 2 — International phone numbers corrupted on export · **High**

**Found on:** 03 (HubSpot contacts). Caught by cell-level round-trip comparison, not by eye.

```
before: '+44 20 7946 0958'
after : "'+44 20 7946 0958"
```

**Root cause:** formula-injection safety matched on the **first character alone**, so every value
beginning `+` was quoted.

**Impact:** export a CRM contact list, re-import it anywhere, and no phone number is valid. Phone
numbers are near-universal in the CRM and HR data this product exists to clean.

**Fix:** a sign followed only by digits, spaces, brackets, dots and dashes cannot name a function,
reference a cell or open a DDE channel — there is no formula to run — so it is exempt. Spec §11
updated first.

**Security verified:** every published injection payload still neutralised — `=cmd|' /C calc'!A0`,
`+cmd|…`, `-2+3+cmd|…`, `@SUM(1+9)*cmd|…`, `=HYPERLINK(…)`, `+SUM(A1:A9)`, `-A1`. Each needs a
letter, a `!` or a `|`, none of which the exemption permits. `-1+1` is arithmetic and still caught.

### Not defects — verified correct behaviour

- **02, 05:** currency and date findings on £ amounts and dd/mm/yyyy are genuine and the proposed
  values are right (`£3,450.00` → `3450.00`, `31/01/2026` → `2026-01-31`).
- **09:** trailing blank lines correctly produced no findings.
- **11, 12:** CRLF and semicolon-delimited CP1252 parsed silently and correctly.
- **13–15:** Excel workbooks parsed with no findings and round-tripped exactly.
- **16, 17:** 2,428 rows of external numeric data round-tripped byte-identically.

---

## 4. Checklist results

| Check | Result |
|---|---|
| 1. Opens in Import Doctor | 17/17 |
| 2. Issues recorded | Yes — 44 across the set |
| 3. Warnings recorded | Yes; **zero reader findings** on all 17 |
| 4. Rows and columns preserved | **17/17 exact** against recorded ground truth |
| 5. Export compared with original | **17/17 cell-by-cell** |
| 6. No data silently lost or invented | **Confirmed after fixes.** Two defects found, both fixed |
| 7. Findings reasonable | Yes after Defect 1; false-positive rate now zero on this corpus |
| 8. Fixes correct | Spot-checked; proposed values correct in every case reviewed |
| 9. Reports match reality | Severity counts reconcile with the engine; row counts match |
| 10. UI understandable | Yes — reviewed across prior sessions; §5 lists the residual gaps |

---

## 5. Remaining risks

| Risk | Severity | Assessment |
|---|---|---|
| **No real published files tested** | **High** | The central limitation. Cannot be closed from this machine; must be closed by a pilot on the customer's own data |
| Export writes no UTF-8 BOM | Medium | Source BOM is consumed and not re-emitted. Non-ASCII names (`Müller`) may render wrongly when the export is opened in Excel — the most likely destination |
| Installer not code-signed | **Critical** | SmartScreen will block the pilot at install. Commercial, not technical |
| No trial / licence enforcement / purchase route | **Critical** | The product cannot be bought |
| Legal texts unreviewed | **Critical** | EULA and privacy policy not seen by a solicitor |
| Duplicate matching is exact, not fuzzy | Medium | `Acme Corp` ≠ `Acme Corp.` Dataset 10's duplicates need the right key column chosen |
| Encoding ambiguity on short samples | Low | cp1250 vs Latin-1 on a 36-byte file. No data lost; user can override |
| Timeliness dimension always N/A | Low | No rule measures it |
| Windows only | Medium | macOS/Linux never executed |

---

## 6. Recommendation

# Approve for a limited enterprise pilot — conditionally.

Both defects found were real, both were capable of corrupting customer identifiers, and both are
now fixed at root cause with tests. What persuades me is *how* they were found: cell-level
round-trip comparison caught the phone corruption, which no amount of looking at the screen would
have revealed. That the product survived 2,478 rows across seven domains with zero row or column
loss, and byte-identical round-trips on external data, is a genuine result.

The engine and the parser are, on this evidence, trustworthy.

**Conditions before the pilot starts:**

1. **Code-sign the installer.** An unsigned binary will not clear the IT department of any
   organisation worth piloting with. This is the first blocker they will hit, before the software
   runs at all.
2. **Get the legal texts reviewed.** No enterprise signs a EULA with a blank governing-law clause.
3. **Provide a licence or trial mechanism.** There is currently no route to a paid relationship.

**Conditions during the pilot:**

4. **Run the customer's own files first, and reconcile row counts by hand for the first week.**
   Both defects here were found by comparing against ground truth, not by using the product. Pilot
   users must be told to do the same.
5. **Emit a UTF-8 BOM on export**, or warn when exporting non-ASCII to CSV. The pilot audience will
   open the output in Excel.

**Not required for the pilot:** fuzzy duplicate matching, macOS/Linux, batch processing.

**What would change my mind to a rejection:** any further defect in the class found here — silent
alteration of a value that the product presents as clean. Two were found in a single day's testing
of reconstructed data. I would want the adversarial and round-trip harnesses (now committed under
`tests/fixtures/`) running in CI on every change before I would call this settled.

---

*17 datasets, 2,478 rows, 7 domains, 5 file encodings, CSV and XLSX. Every defect reproduced from a
minimal input before being fixed. 1,534 tests passing, zero skipped; mypy --strict, ruff and 6/6
import-linter contracts clean. Harnesses committed at `tests/fixtures/qa/` and
`tests/fixtures/adversarial/`.*
