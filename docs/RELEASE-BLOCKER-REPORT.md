# Release Blocker Report — Import Doctor

**Scope:** every Critical and High finding from `RELEASE-CHALLENGE.md`, treated as a production
incident. Verify, find the root cause, fix the design rather than the symptom, prove it with tests,
then try to reject the product again.

**Outcome: the code is ready. The commercial plumbing is not.** Full recommendation in §9.

---

## 1. Verification — and one hypothesis that was wrong

Each finding was reproduced from the smallest input that triggers it before any code changed. One
verification overturned my own first explanation, which changed the fix.

### C1 — silent row loss

```
Input                        Produced
id,name                      rows : 1
1,"Ada Lovelace              row 0: [1, 'Ada Lovelace\n2,Grace\n']
2,Grace                      stats: emitted=1 skipped=0
```

**First hypothesis (wrong):** `newlines_in_values=True` in the pyarrow options causes it.
**Test:** parsed the same bytes with the flag both ways — *identical* result, 1 row either way.
**Actual root cause:** a quoted field spanning newlines is correct per RFC 4180. The reader is
behaving properly. What was missing is that **nothing ever checked the rows handed back against
the file**, and nothing detected a quote left open at end of file.

This mattered: had I acted on the first hypothesis I would have changed quote handling and broken
multi-line values, which are a legitimate and common CSV feature.

### The root cause behind several findings

While verifying C2 I found the larger design fault:

**`ParseResult.issues` had zero consumers.** Nothing in the application ever read it. The parser
built diagnostics — `parser.csv.malformed-row`, "A row had 5 fields and could not be lined up; it
was skipped" — and every one was discarded. Silent data loss was already occurring through code
written specifically to prevent it.

And **`rows_skipped` was hard-coded to `0`** in `base.py`. A field the model defines, the Markdown
report prints as fact, and no parser ever computed.

### Every finding, verified

| ID | Reproduced | Root cause | Silent corruption? | Spec violation? | Architecture rule? |
|---|---|---|---|---|---|
| C1 | Yes | No reconciliation of rows to source; open quote undetected | **Yes — worst case** | Yes, §9 intent | No |
| C2 | Yes | `rows_skipped` hard-coded 0; `ParseResult.issues` unconsumed | **Yes** | Yes | No |
| C3 | Yes | `EmptyDataError` not a `ParserError`; empty guard tested bytes not content | No — visible crash | Yes | **Yes — rule 14** |
| H1 | Yes | Delimiter chosen from body; header/body consistency unchecked | **Yes — schema** | No | No |
| H2 | Yes | Widest row wins silently; `structure.column_count` off by default | **Yes — shape** | No | No |
| H3 | Yes | Detection names an encoding for any bytes; no text-likeness gate | **Yes** | No | No |
| **NEW-1** | Yes | Short Latin-1 detected as `utf-16-be` at confidence 1.0 → **0 rows** | **Yes — total** | No | No |
| **NEW-2** | Yes | Blank lines counted as records → false "rows missing" alarm | No — false alarm | No | No |

Affected components: `parsers/base.py`, `parsers/csv_parser.py`, `parsers/detection.py`,
`ui/app/workspace_controller.py`, and the reporting layer that printed the uncomputed statistic.

---

## 2. Fixes — design, not patches

### Reconnected the reader's diagnostic channel
Reader findings now flow into the issue list, **lead** it, survive re-validation, and an ERROR is
raised in front of the user before they look at the grid. One fix made every existing parser
diagnostic visible for the first time.

### Row accounting became real
A new `_verify` hook on `StreamingParser` runs *after* streaming, when the emitted count is finally
known, and returns both issues and a measured `rows_skipped`. A new `parsers/integrity.py` scans a
file at byte level for quote parity and non-blank line count.

**Parsing is deliberately unchanged.** Quote handling still follows RFC 4180; the module only
*notices*. It also refuses to answer when it cannot be certain: with quotes present a newline may
legitimately sit inside a value, so no row count is claimed at all rather than a guessed one.

### No raw exceptions
`EmptyDataError` is caught, and the empty-input guard asks whether the file has *content* instead
of whether it has *bytes*.

### A text-likeness gate
Detection must now show the bytes are plausibly text — NUL share, control-character share, and the
magic signatures of formats people select by mistake (PDF, zip, PNG, JPEG, ELF, legacy Office).

### Detection must prove its answer
`detect_encoding` now walks candidates in rank order and accepts the first that decodes into
something delimited, instead of trusting a confident guess. This fixed NEW-1, where sixteen bytes
of Latin-1 came back as `utf-16-be` at confidence 1.0 and produced an empty table.

### Structural malformation is reported
Mixed delimiters and ragged rows each raise a named issue. The widening behaviour is **kept** —
discarding the extra values would be the worse failure — but is no longer silent.

**Preserved throughout:** determinism (verified, §4), offline behaviour (no new I/O beyond the
source file), reversibility (untouched), architecture (6/6 contracts), performance (§4), and every
quality gate.

---

## 3. Tests added

**56 new tests**, 1,454 → 1,510.

| File | Covers |
|---|---|
| `test_integrity.py` (19) | Quote parity, escaped quotes, the documented inch-mark false positive, exact reconciliation, refusal to guess, blank/whitespace/CRLF lines, chunk-boundary correctness at four offsets and across a 200,000-row file |
| `test_csv_adversarial.py` (35) | Every blocker end-to-end, six encodings that must keep working, structural malformation, and a clean file that must report **nothing at all** |
| `test_workspace_controller.py` (2) | Reader findings reach the user and survive re-validation |
| `tests/fixtures/adversarial/` | The 34-file generator and the round-two probe, committed |

Each guards a specific defect, and the suite includes explicit false-positive guards — a clean file
producing any reader finding now fails the build.

---

## 4. Risk assessment

| Risk | Assessment |
|---|---|
| **False alarms** | The chief risk, and the reason round two caught NEW-2. Reconciliation is claimed only where it is exact. Verified: all three real customer files parse with **zero** reader findings and unchanged issue counts (18 / 16 / 10). |
| **Performance** | Integrity scan: **0.08 s on 18 MB (236 MB/s), 8% of parse time**. C-level primitives, chunked reads, no full-file buffering. Bounded memory preserved. |
| **Determinism** | Verified over three consecutive runs: identical issue sets and identical fixability. |
| **Regression** | 1,510 passing, zero skips. One regression *was* introduced during the work — the text gate initially rejected BOM-less UTF-16 — caught by the adversarial suite within minutes and fixed. |
| **Known false positive** | A lone inch mark (`5" pipe`) reads as an unterminated quote. Documented and tested. The safer direction: a needless warning costs a moment, silence about a lost record costs the customer's data. |

---

## 5. Round two — attacking the fixes

Twenty new cases aimed at the new checks. **It found a blocker I had introduced.**

Blank lines were counted as records, so a file with trailing newlines — most files a spreadsheet has
touched — reported "3 row(s) are missing. Do not use this data." Exactly the alarm fatigue the
design was meant to avoid. Fixed, tested, re-verified.

Everything else held: emoji, CJK and Arabic accepted as text; CRLF, single-column, semicolon and
pipe files quiet; leading zeros preserved; escaped quotes balanced; open quote at EOF caught.

---

## 6. Remaining known issues

| Issue | Severity | Status |
|---|---|---|
| Installer not code-signed | **Critical** | Certificate purchase. Not a code defect |
| No trial, licence enforcement or purchase flow | **Critical** | The product cannot currently be bought |
| Legal texts unreviewed; governing law blank | **Critical** | Solicitor; longest lead time |
| cp1250/Latin-1 ambiguity on short samples | Medium | `Ångström` → `Ĺngström`. No data lost; user can override via Reopen with import options. Statistical detection on a 36-byte sample is a genuinely hard problem |
| Inch-mark false positive | Low | Documented and tested; deliberate direction |
| No fuzzy duplicate matching | Medium | 1.1 |
| Date rules key off column names | Medium | 1.1 |
| Timeliness dimension always N/A | Medium | 1.1 |
| Accounting negatives `(750.00)` | Medium | 1.1 |
| Four screens lack empty states | Medium | 1.1 |
| No `Ctrl+F`, no `F1` | Low | 1.1 |
| Accessibility unverified beyond naming | Medium | 1.1 |
| macOS / Linux never executed | Low | 1.1 |
| No batch processing | Low | 1.2 |

## 7. Acceptable for 1.0

Everything in the Medium and Low rows above. Each is a **bounded limitation a user can see and work
around**, not a silent failure. The distinction that matters: the product may now be *unable* to do
something, but it no longer *lies* about what it did.

## 8. Deferred to 1.1

Fuzzy duplicate matching · content-based date detection · a Timeliness rule · accounting negatives ·
empty states · keyboard shortcuts · an accessibility audit · macOS and Linux builds.

---

## 9. Final recommendation

# The code is READY. The product is NOT — for commercial reasons only.

Every Critical and High **engineering** finding is fixed at root cause, tested, and re-challenged.
The parser no longer loses, invents or misreports data, and where it cannot be certain it says so
rather than guessing. I would be comfortable putting this engine in front of a paying enterprise
customer.

I would not yet **sell** it, because three things have nothing to do with the code:

1. **Not code-signed.** Windows SmartScreen defaults to "Don't run". Buy the certificate.
2. **No way to take money.** No trial, no licence enforcement, no purchase flow.
3. **Legal texts unreviewed**, governing law blank. Start this now — longest lead time.

**Start the certificate purchase and the solicitor review today; both are waiting on external
parties, not on you.** When those three are done, ship it.

One caveat I will not soften: this round found two Critical defects that had never been caught,
and round two found a third that I introduced while fixing the first. The parser is now covered by
an adversarial suite that did not exist a day ago. **Run it in CI, and add a case every time a
customer sends a file that surprises you.** The technique found what 1,454 tests had not.

---

*All findings reproduced before fixing. 1,510 tests passing, zero skipped; mypy --strict clean;
ruff clean; 6/6 import-linter contracts kept. Verified against the three real customer fixtures,
a 400,000-row file, and 54 adversarial inputs.*
