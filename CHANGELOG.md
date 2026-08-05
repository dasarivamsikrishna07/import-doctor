# Changelog

All notable changes to Import Doctor. Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/);
versions follow [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased] — 1.0 Release Candidate

### Added

- **Legacy Excel (`.xls`) support.** The file picker offered `.xls` and the engine rejected it;
  it now opens, with sheet selection, cell-type mapping, and Excel error cells (`#REF!`)
  imported as empty with an explanatory issue.
- **40 new validation rules**, taking the library from 3 to 52 across all five execution
  scopes — email, phone, URL, regex, enum, range, length, character set, checksum, dates and
  times, numbers and currency, completeness, whitespace and encoding, casing, uniqueness,
  structure, column statistics, and cross-column business rules.
- **All five rule scopes now execute.** `COLUMN`, `CROSS_ROW` and `DATASET` rules were planned
  and then silently skipped, so uniqueness, cross-row consistency and column statistics could
  not run at all. Validation remains a single pass over the dataset.
- **Every advertised repair now works.** 26 rules declared a fixer and only 2 existed, so the
  UI offered "Fix" on 24 rules where it did nothing.
- **Grouped validation results.** Repetitive findings collapse into one expandable summary
  row. On a 200,000-row export, 83,596 findings become 36 readable lines; errors are never
  collapsed and every issue stays available for fixing and drill-down.
- **Help menu**, with an About dialog showing the version and stating the offline guarantee.
- **Drag and drop**: dropping a file onto the window opens it.
- **Application icon** at seven sizes, wired into the app, the wheel and the installer.
- **Windows installer script** (`packaging/importdoctor.iss`). `build_windows.ps1` referenced
  it but the file did not exist, so the documented installer path could not work.
- **Accessibility metadata** across every screen: accessible names for controls that have no
  text of their own, plus status tips on action buttons.

### Fixed

- **Imports no longer refuse dirty files.** A ragged row, or a column that pyarrow typed from
  an all-empty first block, aborted the whole import; reading now recovers with pandas and
  reports the problem as an issue. A 168 MB municipal export that previously failed outright
  imports in under seven seconds.
- **Leading zeros are preserved.** ZIP codes and phone numbers such as `01234` were silently
  imported as `1234`.
- **Late non-ASCII characters no longer crash the import.** A file that is plain ASCII past
  the sniff budget and then hits an accented character raised `UnicodeDecodeError`.
- **ISO timestamps are recognised as dates.** Every date rule silently skipped columns holding
  `2026-08-03T02:06:25.000`, and `date_format` would have offered a "fix" that truncated the
  time away.
- **Duplicate and empty column headers** are de-duplicated per spec instead of producing a
  column literally named `""`.
- **Log path redaction works on Windows.** Qt returns `/`-separated paths there, which bypassed
  the redaction guard entirely — so the `privacy/redact_paths` setting did nothing for the
  paths users actually open.
- **Opt-in rules stay off.** `default_enabled` was declared on every rule and read by nothing.
- Sniffing no longer raises on classic-Mac line endings or fields above the stdlib CSV limit.
- Month-name dates without a comma (`Jan 15 2020`) parse instead of being reported as typos.

### Changed

- **BREAKING** — rule ids align with the validation catalog:
  `completeness.required-field` → `completeness.required_missing`,
  `validity.non-printable` → `encoding.non_printable`. Saved rule preferences referencing the
  old ids will not carry over.
- Exact duplicate-row detection is now opt-in: measured at 107 MB of state on a 200,000-row
  file for zero findings, and the product ships a dedicated duplicate-detection flow.
- `File → Import data…` removed; it was wired to the same action as `File → Open…`.

### Performance

Measured on a 168 MB / 200,000-row × 44-column export:

| | Before | After |
|---|---|---|
| Validation | 2,150 s | 266 s |
| Peak memory | 774 MB → 959 MB | 836 MB |
| Rows shown to the user | 88,926 | 36 |
| Function calls (4k-row profile) | 63.3 M | 45.8 M |

Column pruning skips cells a rule cannot report on; ISO dates are read directly instead of
through fourteen `strptime` attempts per value; sniffing reads its budget instead of the whole
file.

## [0.9.0-beta] — Beta

First tagged build: import, validation, repair, diff, undo/redo, duplicate detection, rule
manager, sessions, crash recovery, reports, target-system templates, column mapping,
normalization, problem-cell highlighting, and the health dashboard.
