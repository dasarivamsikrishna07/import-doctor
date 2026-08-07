# Release Readiness — Import Doctor

**Assessment date:** 2026-08-06 · **Version under test:** 0.9.0-beta · **Verdict: Windows builds and installs; blocked on code signing**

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

## 3a. Fixed after the first assessment

**Duplicate detection now asks which columns identify a duplicate.** It had compared every column,
which only ever matches byte-identical rows — not what a duplicate looks like in a real export. In
the CRM fixture the two Acme records are the same customer with the same contact and the same
value, differing only in a system-assigned id and email casing; the scan reported nothing and the
user concluded their data was clean. `DuplicateService.detect` had always accepted `key_columns`;
nothing asked for them. Tools → Find duplicates now opens a column picker with every column ticked,
so pressing OK reproduces the previous behaviour exactly. Verified against the fixture: every
column → 0 groups, `contact_email` → the pair.

**The bundle has been built and run.** 260MB one-folder bundle; `ImportDoctor.exe` launches, main
window titled "Import Doctor", 164MB working set. This had never been done.

**Building it exposed a broken installer.** PyInstaller 6 places bundled data under `_internal\`,
so the `[Icons]` entries pointing at `{app}\EULA.txt` and `{app}\THIRD-PARTY-NOTICES.txt` named
files that were never at that path — both Start Menu shortcuts were dead, and a customer clicking
"License agreement" on a proprietary product would have got an error. The legal texts are now
copied to the install root, and tests assert `[Files]` and `[Icons]` agree.

**And running the build script exposed a build script that had never run.** Two faults, both
invisible until executed: `$ErrorActionPreference = "Stop"` turns a native command's stderr into a
terminating error, and PyInstaller writes progress to stderr — so the build died on its first INFO
line. Separately, the Inno Setup lookup used `Get-Command iscc`, which searches only PATH; winget
installs Inno Setup per-user under `LOCALAPPDATA` without adding it, so on a machine that *had*
Inno Setup the script reported it missing, skipped the installer and **exited 0** — a green build
producing no installer. Both fixed, and the script now fails loudly if ISCC claims success without
leaving a setup.exe.

**The installer was then built and exercised.** `dist/ImportDoctor-0.9.0-Setup.exe` (69.9MB)
installs silently to a chosen directory (exit 0, 264.8MB on disk); all four Start Menu shortcuts
resolve, including the two repaired above; the installed application launches with its main window;
the uninstaller removes the install directory and every shortcut cleanly.

## 4. Known limitations — deliberate, not yet addressed

These are recorded for a product decision rather than fixed, because each changes what the product
*does* rather than what it says.

1. **Duplicate matching is exact, not fuzzy.** *(The column-choice half of this is now fixed — see
   §3a.)* Matching normalises case and surrounding whitespace, so `JOHN.SMITH@ACME.COM` groups with
   `john.smith@acme.com`. It does **not** normalise punctuation, so `Acme Corp` and `Acme Corp.` are
   still different companies. Fuzzy/similarity matching is a separate tier and does not exist.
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
| PyInstaller bundle | **Built and launched** ✅ — `dist/ImportDoctor`, 260MB, window opens |
| Windows installer | **Built** ✅ — `dist/ImportDoctor-0.9.0-Setup.exe`, 69.9MB, via Inno Setup 6.7.3 |
| Install → run → uninstall | **Verified** ✅ — silent install (exit 0, 264.8MB), all four Start Menu shortcuts resolve, installed app launches, uninstall removes the directory and shortcuts cleanly |
| Code signing | **No certificate** — the one genuine remaining blocker. Unsigned binaries trigger SmartScreen |
| macOS / Linux builds | **Still never executed** — no Mac, and WSL on this box is broken (`0x80072747`). Both scripts were reviewed against the repository and five faults fixed (§5a); each would have stopped the first run |
| Legal texts | Drafted; **need solicitor review**. EULA §10 governing law is deliberately blank |
| Memory profile | ~90MB of validation memory remains unattributed |

## 5a. The macOS and Linux scripts — reviewed, not run

Neither could be executed here: there is no Mac, and WSL on this machine fails with
`Wsl/Service/0x80072747` (repairing it needs `wsl --shutdown`, which would kill the
`docker-desktop` distro). They were instead read against what the repository actually contains,
which is how the two Windows faults were eventually found. Five problems, each fatal on first run:

| Script | Fault |
|---|---|
| macOS | Packaged `dist/ImportDoctor.app`, but the spec ended at `COLLECT` and never emitted a `.app` — `codesign` and `hdiutil` both had nothing to act on. Spec now has `BUNDLE()` under `sys.platform == "darwin"` |
| Linux | Assembled an AppDir with **no `AppRun`**; `appimagetool` refuses one without an executable `AppRun` at its root |
| Linux | Copied its icon from `resources/icons/app.png`, a path that does not exist, with the failure swallowed by `\|\| true` — the AppImage would have shipped iconless with a `.desktop` pointing at nothing |
| Both | Neither was executable (mode `100644`), so `./packaging/build_linux.sh` fails with Permission denied after a clone |
| Both | No `.gitattributes` while `core.autocrlf` is on — a Windows clone rewrites them to CRLF, and a CRLF shell script dies with `bad interpreter: /usr/bin/env bash^M` |

Both also failed *silently*: the Linux script printed "appimagetool not found" and exited 0 — the
same green-build-no-artifact pattern the Windows script had. Both now exit non-zero on a missing
tool and verify the artifact exists rather than trusting the packager's exit code.

Verified as far as Windows allows: both pass `bash -n`, the new macOS platform guard fires
correctly, the AppDir assembly was dry-run against the real bundle and produces every file
`appimagetool` inspects (executable `AppRun`, `.desktop`, matching icon, `usr/bin` payload), and
the Windows build still completes end to end with the modified spec.

**Expect the first real run on each platform to find more.** That is what happened on Windows, and
these scripts have had less exposure. Both now carry a note at the top saying they have never run.

## 6. Quality gates

All green as of this assessment:

```
pytest        1469 passed, 0 skipped
mypy --strict no issues in 184 source files
ruff          all checks passed
ruff format   331 files already formatted
import-linter 6 contracts kept, 0 broken
```

The zero-skips figure matters: until this pass the architecture gate had never actually run.

## 7. Verdict

**Not ready for 1.0, but close.** The engine and workflow
are sound, the data-integrity defects found here are fixed and pinned with tests, duplicate
detection now does what its name promises, and the application has been built and launched as a
frozen bundle.

Windows now builds, installs, runs and uninstalls. What remains is **one purchase and two
machines**:

| Blocker | What unblocks it |
|---|---|
| Not signed | An Authenticode code-signing certificate exported as `.pfx`. Set `SIGN_PFX` / `SIGN_PW` and `build_windows.ps1` signs automatically — that path is written but has never executed |
| No macOS/Linux build | A machine of each; the scripts exist and have never run, so expect them to carry the same never-executed faults the Windows script did |
| Legal risk | Solicitor review; fill in EULA §10 governing law |

Recommended order: obtain a certificate and produce a signed setup.exe → install it on a genuinely
clean Windows machine (this test ran on the build machine, so it proves the installer but not the
absence of a dependency the dev box happens to supply) → run the macOS and Linux scripts and expect
to fix them → solicitor review.

Signing is the only item that blocks a Windows 1.0.
