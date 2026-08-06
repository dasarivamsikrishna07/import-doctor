# Release Readiness — Import Doctor

**Assessment date:** 2026-08-06 · **Version under test:** 0.9.0-beta · **Verdict: needs additional work before 1.0**

This records a product-validation pass in which the application was actually launched and driven
through the customer workflow against realistic dirty files, rather than reviewed as source. Every
finding below was reproduced on screen or in an output file first.

---

## 1. Method

Three synthetic-but-realistic customer exports were used, each carrying the faults its domain is
known for rather than synthetic noise:

| File | Rows | Faults it carries |
|---|---|---|
| `hr_employees.csv` | 10 | leading-zero national IDs, mixed date formats, `$92,500.00`, `2020-02-30`, a near-duplicate person, a spaced email |
| `crm_accounts.csv` | 7 | duplicate accounts differing by id, `bill@initech`, `12345` phone, `U.S.A.` variant, `2026-13-01` |
| `accounting_invoices.csv` | 5 | European decimals, accounting negatives `(750.00)`, due-before-issue, `2026-02-30` |

Each was driven through the real `WorkspaceController` and real widgets: open → validate → health →
fix all → undo → redo → export, then template selection → auto-map → manual map → readiness →
report, then duplicates → rule manager → session save/reopen. Screens were captured after each step
and read.

## 2. What is genuinely good

- **Auto-mapping.** Matched 6 of 10 Workday fields from raw HR headers with no configuration, and
  correctly listed what it could not place rather than guessing.
- **Fix → undo → redo → re-validate.** Correct on every file. Undo reverts exactly one fix and the
  issue count moves accordingly.
- **Sessions.** Round-tripped 10 rows and 18 issues with no drift.
- **Issue aggregation.** 88,926 issues collapse to 36 display rows without hiding errors.
- **The engine is honest about what it cannot do.** Phone numbers, ambiguous European decimals and
  impossible dates are flagged, not guessed at.

## 3. Defects found and fixed in this pass

**Data integrity** — the serious ones, all of which silently corrupted customer data:

| Defect | Effect |
|---|---|
| Email repair deleted interior spaces | `radia perlman@example.com` → `radiaperlman@example.com`: an invented address that bounces while looking repaired |
| Formula-safety quoted plain numbers | `-150.00` → `'-150.00` in an accounting export — no longer a number to any importer |
| Cleanup dropped decimal places | `1,000.00` → `1000` beside an untouched `200.00`: the *cleaned* column less consistent than the dirty one |
| Date rules skipped columns not named "date" | `2026-13-01` in `last_contact` never flagged, while the same value in `hire_date` was |
| Report mixed two runs | One report claimed both 18 and 10 issues, with a score of 75 where the screen said 97 |

**Trust and comprehension:**

- "98 / Good" — defined by spec as *Export-ready* — was shown for a file containing an impossible
  date. An unresolved error now caps the band at Fair, and the screen states why. The number is
  unchanged: it answers "how clean is this data?", the band answers "can I ship it?".
- Errors sorted to the **bottom** of the issue list (severity compared as words: Warning > Info >
  Error), and expanding a group scattered its issues through the table.
- Rows were numbered from **0** on every surface; a spreadsheet has no row 0.
- INFO-only rules reported "0 issues" beside a non-zero affected-row count in the same table row.

**Features that existed but were unreachable** — the recurring defect class in this codebase:

- `PreferencesDialog` had no menu item, command or shortcut. Theme, font scale, auto-validate and
  log level were all unreachable.
- The UI font scale would not have worked even if opened: `apply_font_scale()` had no callers, and
  could not have helped, since the stylesheet sets `font-size` on `QWidget` and overrides the
  application font. It is now applied to the font tokens the stylesheet is built from.
- The import-linter contract test guarded on `shutil.which`, which misses the venv script
  directory — so the architecture gate **skipped on every run** while reporting as passing.

**Presentation:**

- The template picker elided every system name to a bare `…`; QuickBooks, HubSpot, Salesforce,
  Workday and Shopify were indistinguishable in a picker of systems.
- The mapping button read "Apply  validate" — Qt eats a lone `&` as a mnemonic.
- The readiness banner said "6 blocker(s)" above a table where every required field showed
  "Mapped"; that count is data errors, not mapping problems.
- The diff truncated the values it exists to show, and rendered a whitespace fix as
  `Grace → Grace`.
- Opening a file always stopped for an options dialog whose every field defaulted to auto-detect.
- Exporting over an existing file dead-ended after the user had already clicked "Replace".

## 4. Known limitations — deliberate, not yet addressed

These are recorded for a product decision rather than fixed, because each changes what the product
*does* rather than what it says.

1. **Duplicate detection only finds byte-identical rows.** `DuplicateService.detect` already accepts
   `key_columns`, but the controller passes every column and nothing exposes the choice. Real CRM
   and HR duplicates differ by id, casing or spacing, so the tool reports "no duplicates" on files
   full of them. The status message now says what was compared. *Wiring the existing capability
   through is the single highest-value change remaining.*
2. **Date validation keys off column names.** Widened to token matching over a larger vocabulary
   (guarding the `last_name`/`last_contact` collision), but a date column named `period_3` still
   gets no date checks. Closing this needs content-based column profiling threaded through
   `RuleContext` — an architectural change.
3. **Accounting negatives `(750.00)` have no rule** and pass through untouched.
4. **A lone European decimal `500,00` is genuinely ambiguous** and is deliberately left alone, which
   means one cell in a row can be converted while its neighbour is not.
5. **Cross-field date logic** (due date before issue date) is opt-in and not enabled by default.

## 5. Release blockers outside the code

| Item | State |
|---|---|
| Windows installer | **Never built** — Inno Setup is not installed on the build machine |
| Code signing | **No certificate**; unsigned binaries will trigger SmartScreen |
| macOS / Linux builds | Scripts exist, **never executed** |
| Legal texts | Drafted; **need solicitor review**. EULA §10 governing law is deliberately blank |
| Memory profile | ~90MB of validation memory remains unattributed |

## 6. Quality gates

All green as of this assessment:

```
pytest        1460 passed, 0 skipped
mypy --strict no issues in 183 source files
ruff          all checks passed
ruff format   331 files already formatted
import-linter 6 contracts kept, 0 broken
```

The zero-skips figure matters: until this pass the architecture gate had never actually run.

## 7. Verdict

**Not ready for 1.0.** The engine and workflow are sound, and the data-integrity defects found here
are fixed and pinned with tests. Two things stand between this and a 1.0:

- **Duplicate detection is the one feature that does not do what its name promises.** It is a
  headline capability for the CRM and HR audiences, and on their data it currently finds nothing.
- **Nothing has ever been packaged.** No installer has been built, nothing is signed, and no
  non-Windows build has been executed. Until a customer can install this, release readiness is
  untested regardless of how the application behaves in a development checkout.

Recommended order: wire duplicate key columns → build and sign an installer → run one end-to-end
install-and-use test on a clean machine → solicitor review of the legal texts.
