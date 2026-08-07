# Commercial Readiness Assessment — Import Doctor

**Prepared as:** external software quality consultancy.
**Question:** is this ready for paying enterprise customers?
**Answer: READY FOR PILOT.** Not 1.0. Blockers in §6 — none of them engineering.

---

## 1. Real customer workflows

Eight complete workflows, each verified across fourteen checkpoints against the objects the
services actually return. Nothing accepted because a document claims it.

| Domain | File | Rows × Cols | Headers | Cells | Encoding | Formulas | Report | Health | Normalize | Dupes | Template | Session | Recovery |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| HR | Workday staff | 5 × 9 | ok | ok | utf-8 | safe | ok | 100 Good | 9 | 0 | 9/10 | ok | ok |
| CRM | HubSpot contacts | 4 × 10 | ok | ok | utf-8-sig | safe | ok | 100 Good | 10 | 0 | 7/11 | ok | ok |
| ERP | mpg (real) | 398 × 9 | ok | ok | utf-8 | safe | ok | 100 Good | 9 | 0 | n/a | ok | ok |
| Accounting | Invoice ledger | 4 × 9 | ok | ok | utf-8 | safe | ok | 99 Good | 9 | 0 | 1/10 | ok | ok |
| Government | US births (real) | 5,479 × 5 | ok | ok | utf-8 | safe | ok | 100 Good | 5 | 0 | n/a | ok | ok |
| Healthcare | Appointments | 5 × 7 | ok | ok | utf-8 | safe | ok | 100 Good | 7 | 0 | n/a | ok | ok |
| Education | College majors (real) | 173 × 21 | ok | ok | utf-8 | safe | ok | 100 Good | 21 | 0 | n/a | ok | ok |
| eCommerce | Shopify products | 3 × 10 | ok | ok | utf-8 | safe | ok | 99 Good | 10 | 0 | 10/11 | ok | ok |

**8 workflows · 0 failures.** Every cell survived export and re-import. Report severity counts
reconcile with the engine. Undo restored the prior state and redo restored it again, exactly.
Session files round-tripped with their fix journal intact.

One number to read carefully: **Accounting mapped 1/10** against the QuickBooks *customers*
template. That is correct behaviour — an invoice ledger is not a customer list, and the mapper
declined to force columns rather than guessing. It is a mismatch in my test selection, not a defect.

**Supporting evidence from this engagement:** 30 real public datasets (1.6M rows, 12 industries)
round-tripped with zero row or column loss; a 250 MB zip bomb and a ~1.2 GB nested bomb both
refused in 0.02s with no memory growth; path traversal inside an xlsx refused with nothing written
outside the archive; 1M rows imported in 4.4s with RSS bounded at +117 MB.

### Defect found and fixed during this assessment

**Application data written to a Unix path on Windows.** The documentation states Windows logs
belong in `%LOCALAPPDATA%\ImportDoctor\logs`; the implementation used XDG paths on every platform
and wrote to `C:\Users\<user>\.local\state\ImportDoctor\logs`. Implementation wins, and the
implementation was wrong for the only supported platform.

Why it mattered beyond tidiness: **a support engineer following the manual would not have found a
customer's log file.** Now uses each platform's own convention. Three regression tests.

---

## 2. Usability review — first-time customer, no documentation

**The core workflow is completable unaided.** Open → read the issue list → Fix all → export. The
issue messages are sentences, not error codes ("This date cannot exist, so it was probably
mistyped"), and errors sort to the top.

Findings that remain, none of them blocking:

| Finding | Severity | Note |
|---|---|---|
| Four screens have no empty state | Medium | Validation, Quality, Mapping and Rule Manager render blank before a file is open. Dashboard, Data, Diff and Duplicates do have one — the inconsistency is what reads as unfinished |
| No `Ctrl+F` for the issue search | Medium | The most-used control on the busiest screen has no shortcut. No `F1` either |
| Terminology drifts in one place | Low | "issues" in the app, "blockers" on one banner, "failures" in the report — the same concept |
| Duplicate detection needs explaining | Medium | Comparing every column finds nothing on real duplicates. The column picker solves it, but a first-time user will conclude the feature is broken before finding it |
| Validation on a large file has no completion estimate | Medium | 126s on 1M rows. Progress exists; a time estimate does not |

**Only one is worth changing before a pilot:** the duplicate-detection default. Everything else is
polish that a pilot will survive.

## 3. Installation review — as an IT department

| Item | Finding |
|---|---|
| **Installer** | Builds and works. Verified: silent install (exit 0, 264.8 MB), all four Start Menu shortcuts resolve, application launches, clean uninstall removing directory and shortcuts |
| **Privileges** | `PrivilegesRequired=lowest` — per-user install, **no admin prompt**. Good |
| **SmartScreen** | **BLOCKER.** Unsigned. Windows shows "Windows protected your PC" with *Don't run* as the default action |
| **Windows Defender** | No behaviour likely to trigger heuristics: no network, no registry writes beyond the installer, no process injection |
| **Data location** | Now `%LOCALAPPDATA%\ImportDoctor` (fixed in this engagement) |
| **Logging** | Rotating file log, 5 MiB × 5, local only, path redaction on. No network handlers |
| **Updates** | An update checker exists and is user-disablable. It is the single optional network call in the product |
| **Crash recovery** | Lock file plus append-only journal; verified working in all eight workflows |
| **Portable mode** | **Not supported.** Some locked-down environments require it |
| **Licensing** | Three tiers exist in code; **no enforcement, no key mechanism, no activation** |

**Would a company allow installation? Not today — solely because it is unsigned.** Everything else
in this table would pass review.

## 4. Selling review — five buyers

| Buyer | Verdict | What stops them | What convinces them |
|---|---|---|---|
| **CIO** | Not yet | Unsigned binary; no vendor track record; no support SLA | Offline architecture — no data egress means no DPIA, no vendor risk review |
| **Data Manager** | **Yes** | Wants fuzzy duplicate matching | Deterministic engine, full audit trail, reversible changes. The closest thing to an enthusiastic buyer |
| **Operations Manager** | **Yes** | Price against a task currently done "for free" by staff | Removes the failed-upload loop. The core persona |
| **HR Manager** | Cautious yes | Needs certainty that staff data never leaves the machine | It genuinely cannot leave — there is no network path |
| **Finance Manager** | Cautious yes | Accounting negatives `(750.00)` unhandled; wants an audit-ready artefact | The Markdown report is exactly that artefact |

**Nobody rejects the product on capability.** Two reject on commercial maturity — signing,
support, and a purchase route.

## 5. Release candidate checklist

### Engineering
| Item | Status |
|---|---|
| Test suite green, no skips (1,546) | **DONE** |
| mypy --strict, ruff, format, 6/6 import contracts | **DONE** |
| Round-trip fidelity across 30 real datasets | **DONE** |
| Eight domain workflows, fourteen checkpoints | **DONE** |
| Security: zip bombs, traversal, injection, unicode | **DONE** |
| Performance to 1M rows, bounded memory | **DONE** |
| Installer builds, installs, runs, uninstalls | **DONE** |
| Platform-correct data and log locations | **DONE** |
| Validation speed on 1M rows (126s) | **OPTIONAL** — acceptable with progress and cancel |
| Fuzzy duplicate matching | **OPTIONAL** — 1.1 |
| macOS / Linux builds | **OPTIONAL** — Windows-only 1.0 per PRD R7 |
| Portable mode | **OPTIONAL** |

### Commercial
| Item | Status |
|---|---|
| Pricing decided | **BLOCKED** |
| Trial mechanism | **BLOCKED** — no way to evaluate |
| Licence enforcement / key issuance | **BLOCKED** — tiers exist in code, nothing enforces them |
| Purchase and invoicing route | **BLOCKED** — the product cannot be bought |
| Refund policy | **BLOCKED** |

### Legal
| Item | Status |
|---|---|
| EULA drafted | **DONE** |
| Privacy policy drafted | **DONE** |
| Third-party notices, LGPL compliance | **DONE** |
| Solicitor review | **BLOCKED** |
| EULA §10 governing law | **BLOCKED** — deliberately blank |

### Support
| Item | Status |
|---|---|
| Local logs with redaction | **DONE** |
| Crash recovery | **DONE** |
| Documented log location now correct | **DONE** |
| Support channel and hours | **BLOCKED** |
| Escalation path / bug intake | **BLOCKED** |
| Known-issues list for support staff | **DONE** — `QA-EVALUATION.md`, `RELEASE-CHALLENGE.md` |

### Documentation
| Item | Status |
|---|---|
| 40+ specification documents, kept current | **DONE** |
| Product handbook for demo and support | **DONE** |
| End-user manual / quick-start guide | **BLOCKED** — nothing written for the customer |
| Installation guide for IT | **BLOCKED** |

### Marketing
| Item | Status |
|---|---|
| Positioning and pitches | **DONE** — handbook §9 |
| Competitor analysis | **DONE** |
| Website / landing page | **BLOCKED** |
| Demo dataset and script | **DONE** |
| Case study or reference customer | **BLOCKED** — none exist |

---

## 6. Final decision

# READY FOR PILOT

Not 1.0.

**Why the engine earns a pilot.** Eight domain workflows across fourteen checkpoints, zero
failures. 30 real public datasets, 1.6 million rows, no row or column ever lost, every cell
identical through export and re-import. Zip bombs and path traversal refused cold. Memory bounded
at a million rows. Undo, redo, sessions and recovery verified working, not assumed. Where the
engine cannot be certain — an ambiguous email, an impossible date — it refuses to guess, and that
discipline is the reason its other answers are worth trusting.

**Why it is not 1.0.** Every remaining blocker prevents a customer from *buying, installing, or
being supported* — none prevent the software from working:

1. **The installer is unsigned.** SmartScreen defaults to *Don't run*. This stops the pilot before
   the application executes. Buy the certificate.
2. **There is no way to pay.** No trial, no licence enforcement, no purchase route. Three tiers
   exist in code and nothing checks them.
3. **The legal texts are unreviewed** and the EULA's governing law is blank. No enterprise signs
   that.
4. **There is no end-user documentation.** 40 specification documents serve the developer; the
   customer has nothing, and support has no manual to point at.
5. **There is no support channel.** No stated hours, no escalation path, no bug intake.

Fix 1, 3 and 5 and you can run a pilot. Fix 2 and 4 as well and you can sell 1.0.

**One condition on the pilot itself:** the duplicate-detection default compares every column and
therefore finds nothing on the duplicates real CRM and HR data contain. Brief pilot users to use
the column picker, or they will conclude a working feature is broken.

**What would move this to NOT READY:** any recurrence of silent data alteration — a value changed
while the product reports the file as clean. Three separate defects of that class were found and
fixed across this engagement. The harnesses that caught them are committed under
`tests/fixtures/`; run them in CI on every change.

---

*Assessment based on: 8 domain workflows × 14 checkpoints; 30 real public datasets (1.6M rows, 12
industries); 34 adversarial malformed files; security sweep including zip bombs, path traversal,
formula injection and unicode attacks; performance measured at 100k, 500k and 1M rows; and a
verified install/run/uninstall cycle. 1,546 tests passing, zero skipped; mypy --strict, ruff and
6/6 import-linter contracts clean.*
