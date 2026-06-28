# UX Specification

**Document:** 05-ui-ux/07-ux-specification.md
**Status:** Draft v1.0
**Last updated:** 2026-06-28
**Related:** [01-ui-architecture.md](01-ui-architecture.md), [02-design-system-and-theming.md](02-design-system-and-theming.md), [03-screens-and-layouts.md](03-screens-and-layouts.md), [04-keyboard-shortcuts.md](04-keyboard-shortcuts.md), [05-accessibility.md](05-accessibility.md), [06-diff-viewer-ui.md](06-diff-viewer-ui.md), [../00-overview/03-personas-and-use-cases.md](../00-overview/03-personas-and-use-cases.md), [../03-engine/05-health-score.md](../03-engine/05-health-score.md), [../03-engine/06-fix-engine.md](../03-engine/06-fix-engine.md), [../03-engine/07-undo-redo.md](../03-engine/07-undo-redo.md), [../03-engine/08-diff-engine.md](../03-engine/08-diff-engine.md)

## Purpose

This document specifies the **experience and interaction design** of Import Doctor: the principles, mental model, journeys, states, feedback patterns, and micro-copy that make the product feel trustworthy and effortless. It is deliberately **complementary** to [03-screens-and-layouts.md](03-screens-and-layouts.md) (which fixes *what each screen contains*) and to [01-ui-architecture.md](01-ui-architecture.md) (which fixes *how the UI is wired*). Where those documents define structure, this one defines **behavior over time, decision-making, and language**. When a conflict appears, the screen/architecture documents win on structure and this document wins on interaction intent.

## Table of Contents

1. [UX principles & heuristic commitments](#1-ux-principles--heuristic-commitments)
2. [Mental model: spreadsheet-familiar, doctor-guided](#2-mental-model-spreadsheet-familiar-doctor-guided)
3. [Information architecture & navigation model](#3-information-architecture--navigation-model)
4. [Progressive disclosure strategy](#4-progressive-disclosure-strategy)
5. [End-to-end user journeys per persona](#5-end-to-end-user-journeys-per-persona)
6. [Onboarding & first-run experience](#6-onboarding--first-run-experience)
7. [Feedback & system-status patterns](#7-feedback--system-status-patterns)
8. [Empty, loading, and error states (with copy)](#8-empty-loading-and-error-states-with-copy)
9. [Safe-fix: preview-before-commit UX](#9-safe-fix-preview-before-commit-ux)
10. [Undo discoverability](#10-undo-discoverability)
11. [Bulk-fix confirmation UX](#11-bulk-fix-confirmation-ux)
12. [Triage workflow for thousands of issues](#12-triage-workflow-for-thousands-of-issues)
13. [Health-score comprehension](#13-health-score-comprehension)
14. [Notifications & toasts](#14-notifications--toasts)
15. [Micro-copy & tone guidelines](#15-micro-copy--tone-guidelines)
16. [Keyboard-first interaction philosophy](#16-keyboard-first-interaction-philosophy)
17. [Usability testing plan & success criteria](#17-usability-testing-plan--success-criteria)
18. [Open questions & future](#18-open-questions--future)

---

## 1. UX principles & heuristic commitments

Import Doctor's interaction design is governed by five product principles, each grounded in Nielsen's heuristics and mapped to concrete, testable commitments. These are obligations, not aspirations: every screen and flow is reviewed against this table.

| # | Principle | Nielsen heuristic(s) | Concrete commitment in Import Doctor |
|---|-----------|----------------------|--------------------------------------|
| P1 | **Never surprise, never destroy** | #1 Visibility of status, #3 User control, #5 Error prevention | The original source file is *never* mutated (fixes apply to a staging layer; see [../03-engine/06-fix-engine.md](../03-engine/06-fix-engine.md)). Every change is reversible. Every bulk/destructive action previews and confirms. |
| P2 | **Speak the user's language** | #2 Match between system & real world | Plain-language issue messages, spreadsheet vocabulary (rows, columns, cells, sheets), no stack traces in the UI, role-aware examples. |
| P3 | **Always show what's happening** | #1 Visibility, #4 Consistency | Determinate progress with counts and cancel; streaming results; live status bar; "stale" badges when a number may be outdated. |
| P4 | **Make the right thing the easy thing** | #6 Recognition over recall, #7 Flexibility, #8 Minimalist design | One-keystroke happy path (accept detected import → Fix All Suggested → Export). Progressive disclosure hides power behind clear affordances. Command palette for recall-free access. |
| P5 | **Recover gracefully** | #9 Help users recover from errors, #10 Help & docs | Errors name a cause and a next step. Undo/redo and crash recovery are first-class. Contextual "Why flagged?" explanations on every issue. |

**Heuristic coverage matrix.** Used in design review to confirm no heuristic is unaddressed.

| Heuristic | Where addressed | Primary section |
|-----------|-----------------|-----------------|
| 1 Visibility of system status | Status bar, streaming counts, progress cards, health "stale" badge | §7, §8 |
| 2 Match real world | Spreadsheet model, plain messages, persona examples | §2, §15 |
| 3 User control & freedom | Staging + Apply/Discard, undo/redo, Cancel on every worker, Esc to dismiss | §9, §10 |
| 4 Consistency & standards | Global state conventions, OS-native dialogs, standard shortcuts | [03-screens-and-layouts.md §15](03-screens-and-layouts.md#15-global-states--conventions), §16 |
| 5 Error prevention | Import preview, affected-count confirmation, disabled-with-reason actions | §9, §11 |
| 6 Recognition over recall | Filter chips, visible active state, command palette shows shortcuts | §12, §16 |
| 7 Flexibility & efficiency | Keyboard-first, bulk fixes, profiles, palette | §11, §16 |
| 8 Aesthetic & minimalist | Progressive disclosure, advanced behind toggles | §4 |
| 9 Error recovery | Plain-language errors + next step, retry, undo | §8, §10 |
| 10 Help & documentation | "Why flagged?", tooltips, onboarding, sample data | §6, §15 |

---

## 2. Mental model: spreadsheet-familiar, doctor-guided

Every target persona ([../00-overview/03-personas-and-use-cases.md](../00-overview/03-personas-and-use-cases.md)) shares one mental model — **the spreadsheet** — and one shared frustration: *manual cleaning steals time from real work*. Import Doctor's experience is built on a two-layer metaphor:

1. **The spreadsheet you already understand.** The central grid behaves like a familiar spreadsheet: rows, columns, cells, sheets, in-cell editing, find, sort. Nothing about the data surface should require relearning. This is the *recognition* anchor.
2. **The doctor on top of it.** The product layers a diagnosis-and-treatment metaphor over the spreadsheet: it *examines* (validate), *diagnoses* (issues), *recommends treatment* (suggested fixes), lets you *preview the treatment* (diff), *treat* (apply), and produces a *clean discharge* (export) with a *chart* (change-log). This metaphor is reinforced by the product name and by the health score.

**Design implications of the model:**

- **The grid is home.** Issues, health, and history are *lenses on the grid*, not separate destinations. Selecting an issue always moves the grid and highlights the cell — the user never loses their spatial anchor.
- **Fixes are edits, not magic.** A suggested fix is shown as "old → new" in spreadsheet terms. There is no opaque transformation; the user can always see the literal cell change.
- **Nothing is committed until the user says so.** Like editing a copy of a workbook, staged changes are clearly provisional until Apply/Export.
- **Vocabulary is borrowed, not invented.** We say "column", not "field"; "row", not "record" (except where duplicate *records* read more naturally); "sheet" for Excel. See the glossary in [../00-overview/02-glossary.md](../00-overview/02-glossary.md) for canonical terms.

**Anti-patterns we explicitly avoid** (each broke the model in research on Power Query / rigid importers):

- A separate transformation language or formula DSL gating the happy path.
- Rigid "map every column or you can't proceed" wizards that block exploration.
- Hiding the actual data behind an abstract issue list with no way back to the cell.

---

## 3. Information architecture & navigation model

### 3.1 Structural model

Import Doctor is a **single-window, multi-session, dock-based workspace** — the IDE/database-client pattern (think VS Code, DBeaver), not a linear wizard. The wizard-like guidance from research is delivered through *defaults, ordering, and empty-state CTAs* inside this flexible shell, not by locking the user into steps.

```mermaid
flowchart TD
    Launch([Launch]) --> Welcome[Welcome / Empty State]
    Welcome -->|open / drop / sample| Import[Import Options dialog]
    Welcome -->|recent| Workspace
    Import -->|parse worker| Workspace[Main Workspace - per session tab]

    subgraph Workspace_lenses [Lenses on the grid - always available docks]
        Grid[Data Grid - HOME]
        Issues[Issue Explorer]
        Health[Health Score]
        History[Action History]
    end
    Workspace --> Grid
    Grid <--> Issues
    Grid <--> Health
    Grid <--> History

    Workspace -->|Schema menu| Schema[Schema Editor]
    Workspace -->|dup issues| Dupes[Duplicate Review]
    Workspace -->|Ctrl+E| Export[Export dialog]
    Workspace -->|Ctrl+Shift+P| Palette[Command Palette overlay]
    Palette -.overlays any screen.-> Workspace
    Export -->|export worker| Done([Clean file + change-log])
```

### 3.2 Navigation principles

- **Three navigation planes, three input modes.**
  - *Spatial* (mouse/touch): docks, tabs, grid scroll.
  - *Hierarchical* (menus/toolbar): discoverable, every command lives in a menu.
  - *Recall-free* (command palette `Ctrl+Shift+P`, quick-open `Ctrl+P`): the power-user superhighway and the canonical mirror of the command registry.
  Every command is reachable in **at least two** of these planes (one discoverable, one fast).

- **Sessions are tabs, not windows.** Multiple files open as tabs in one window; background work per session shows as a chip. State (filters, fixes journal, schema, view) is per-session and restored on reopen.

- **The grid never disappears.** Modal surfaces are reserved for *commitment* moments (Import, Export, destructive confirmations) and *configuration* (Settings, Plugins). Everything used *during* triage is a non-modal dock so the user keeps context.

- **Bidirectional links.** Issue ↔ cell, dimension ↔ filtered issues, history entry ↔ dataset state. Selecting in one lens updates the others; the relationship is never one-way.

### 3.3 Wayfinding

At all times the user can answer the four wayfinding questions without thinking:

| Question | Answered by |
|----------|-------------|
| *Where am I?* | Active session tab, focused dock title, breadcrumbs in dialogs |
| *What's the state of my data?* | Health gauge + status bar (rows / issues / dirty `*`) |
| *What's happening right now?* | Status-bar progress + streaming counts |
| *How do I get back?* | `Esc` dismisses overlays; Undo/redo; Action History jump-to-state |

---

## 4. Progressive disclosure strategy

The product must feel *simple to an accountant and powerful to a data analyst* at the same time. We resolve this tension with three disclosure layers. The default presentation is always Layer 1; Layers 2–3 are revealed by explicit, labeled affordances and remembered per user.

| Layer | Audience | Surfacing | Examples |
|-------|----------|-----------|----------|
| **L1 — Default / guided** | All personas, first run | Visible by default | Detected import options pre-filled; "Fix All Suggested"; a single health number; flat issue list grouped by rule; standard export defaults (CSV/UTF-8). |
| **L2 — On request** | Intermediate users | "Show advanced", expanders, secondary toolbar | Per-format parse options (decimal/thousands/date hint, sheet selection); per-dimension health bars; grouping/sort/filter beyond defaults; per-field duplicate merge; change-log export. |
| **L3 — Power** | Analysts, consultants, plugin authors | Command palette, Settings ▸ Advanced, Schema editor, Plugin manager | Rule parameter tuning & profiles; regex/range/enum schema constraints; fuzzy thresholds; remapped shortcuts; plugin permissions; logging level. |

**Rules of disclosure:**

1. **Never hide the next step.** Disclosure hides *power*, never the primary path. The CTA to advance (Import, Fix, Export) is always at L1.
2. **Detected before declared.** Anything the engine can infer (format, encoding, delimiter, draft schema) is pre-filled at L1; the user *confirms* rather than *configures*.
3. **Disclosure is sticky and per-scope.** If a user opens "Advanced" in Export, it stays open for that session and is remembered as a preference; it does not re-collapse and force re-discovery (recognition over recall).
4. **One reveal, one concept.** An expander reveals a coherent group, not a grab-bag — reduces the "where did the thing go?" tax.
5. **Reversible reveal.** Collapsing advanced options never discards entered values.

---

## 5. End-to-end user journeys per persona

The canonical journey is **Open → Validate → Triage → Fix → Preview → Export**. Below, the master flow is annotated, then specialized per persona. Personas are drawn from [../00-overview/03-personas-and-use-cases.md](../00-overview/03-personas-and-use-cases.md).

### 5.1 Master journey (annotated)

```mermaid
flowchart TD
    A[Open: drop / Open File / recent / sample] --> B[Import Options: confirm detected settings]
    B --> C[Parse worker streams into Dataset]
    C --> D[Validate worker streams Issues in batches]
    D --> E{Issues found?}
    E -- No --> Z1[Success empty state: data looks clean - Export]
    E -- Yes --> F[Issue Explorer fills - Health computes - grid annotates]
    F --> G[Triage: filter / group / sort / search]
    G --> H[Select issue -> grid scrolls + inline diff preview]
    H --> I{How to fix?}
    I -- Single --> J[Accept suggested fix -> staged FixCommand]
    I -- Bulk --> K[Fix All of rule -> preview affected count + diff]
    I -- Manual --> L[Edit cell in grid -> staged FixCommand]
    I -- Defer --> M[Ignore / skip -> issue marked, stays in list muted]
    J --> N[Health updates live - issue clears - history grows]
    K --> O[Confirm if over threshold] --> N
    L --> N
    M --> G
    N --> P{More to do?}
    P -- Yes --> G
    P -- No --> Q[Review Action History - optional re-validate]
    Q --> R[Export dialog: format + options + change-log]
    R --> S[Export worker streams clean file] --> T([Done: Reveal / Open])
```

**Annotations (decision points & UX intent):**

- **A → B (open):** the whole window is a drop target; `Try sample data` exists so a first-timer can experience the full loop with zero risk. Detection runs immediately so B is a *confirm*, not a *form*.
- **C/D (parse + validate):** streaming is the headline UX. First issues appear in < 2s ([../01-requirements/02-non-functional-requirements.md](../01-requirements/02-non-functional-requirements.md)); the user can start triaging *before* the scan finishes. A visible count climbs with a "still scanning…" hint so a partial list never reads as "complete and small."
- **G (triage):** the entire scale problem (thousands of issues) is handled here — see §12. Defaults sort by severity then row.
- **H (select):** the bidirectional link is the trust anchor — the user sees the literal cell *and* the proposed value.
- **I (fix):** four fix modes coexist; the user is never forced to choose "auto" vs "manual" up front.
- **K → O (bulk):** preview + affected-count + threshold confirmation = the safe-fix contract (§9, §11).
- **N (feedback):** health, issue list, and history all react to every fix — closing the feedback loop.
- **R/S (export):** the original file is untouched; output is new; the change-log is the audit artifact several personas need.

### 5.2 Persona journeys

#### Accountant / finance (Maya) — "the numbers must be exact"
- **Context:** Quarterly sales CSV, currency with thousands separators, mixed date formats, a few blanks.
- **Path & deviations from master:** At **B** she opens L2 to set *decimal = `.`*, *thousands = `,`* (recognizes her locale). At **G** she filters to **Validity** by clicking the Validity dimension in Health (drill-down). At **K** she uses *Standardize dates → ISO* and *Strip currency formatting* as bulk fixes, each previewed. She **rejects** "Fill missing amount with 0" (a 0 would corrupt a total) and instead edits those cells manually after checking source — exactly the control P1 guarantees. At **R** she enables **change-log export** for her audit file.
- **Success signal:** Validity dimension reaches 100; no `NaN`/zero introduced silently.

#### HR / payroll admin (Devon) — "import without re-typing"
- **Context:** Employee XLSX, duplicate joiners, inconsistent name casing, date-of-birth format drift.
- **Deviations:** At **B**, selects the correct **sheet**. Uses **Duplicate Review** from a duplicate badge; keeps the most-complete record per group (auto-resolve by completeness), reviewing the few low-confidence fuzzy matches one by one. Bulk-applies "Title-case names". Exports XLSX preserving sheet name.
- **Success signal:** Uniqueness dimension green; a defensible record kept per duplicate group.

#### Data analyst (Sam) — "power and speed, keyboard-first"
- **Context:** Large CSV (1M+ rows), wants repeatable cleaning.
- **Deviations:** Lives in the **command palette**. Drives triage by typing (`@` go-to issue, `:` go-to row). Builds/tunes a **profile** of rules and reuses it across files. Defines a **Schema** with regex/range/enum constraints and validates against it. Saves an **export profile**. Rarely touches the mouse.
- **Success signal:** Cleans a second similar file in a fraction of the time by reapplying profile + schema.

#### SAP / ERP consultant (Priya) — "it must satisfy a rigid target system"
- **Context:** Master-data load with strict column types, required fields, code lists (enums).
- **Deviations:** **Imports a Schema JSON** that mirrors the target system; validation emits typed issues. Triages **Errors first** (will be rejected by ERP), Warnings later. Exports with exact delimiter/encoding the target expects, plus change-log for the migration record.
- **Success signal:** Zero ERROR-severity issues remain; export matches the target spec.

#### Small-business owner (inventory) — "just make it work"
- **Context:** Product CSV with inconsistent SKUs, missing prices, stray whitespace.
- **Deviations:** Stays entirely at **L1**. Uses **Try sample data** first to learn. One click "Fix All Suggested", glances at the preview count, applies, exports with defaults.
- **Success signal:** Completes the full loop without opening any advanced panel.

---

## 6. Onboarding & first-run experience

**Philosophy:** *Earn trust in the first 60 seconds by producing a real, reversible result.* No mandatory tour, no account, no setup. Onboarding is **opportunistic and skippable**, layered onto the normal UI rather than blocking it.

### 6.1 First-run sequence

```mermaid
flowchart LR
    L([First launch]) --> W[Welcome / empty state]
    W --> C{First action}
    C -->|Try sample data| S[Loads bundled dirty fixture]
    C -->|Open / drop own file| O[Import Options]
    S --> T[Workspace with 3-4 one-time coach marks]
    O --> T
    T --> U[User completes loop -> first 'undo available' hint]
    U --> V[Subtle 'You're set' - coach marks never shown again]
```

### 6.2 Components

| Element | Behavior | Copy guidance |
|---------|----------|---------------|
| **Welcome screen** | The empty state ([03-screens-and-layouts.md §2](03-screens-and-layouts.md#2-welcome--empty-state--file-drop)) *is* the onboarding home: big drop zone + `Try sample data` + Quick start list. | "Drop a file here, or open one. Nothing leaves your computer." |
| **Try sample data** | Loads a bundled fixture full of representative issues so the user can run the entire loop risk-free. | Button: "Try sample data". After load, a one-time banner: "This is sample data — explore freely." |
| **Coach marks** | Max **4** lightweight, dismissible callouts on first workspace, pointing at: Issue Explorer, the inline diff, Fix All Suggested, Health gauge. Appear once, never again; `Esc` or "Got it" dismisses all. | Each ≤ 12 words, action-oriented: "Issues live here. Click one to see the fix." |
| **First-fix reinforcement** | The first time a fix is staged, a toast surfaces undo discoverability: "Fixed 1 value. Undo with Ctrl+Z." | Teaches the safety net at the exact teachable moment. |
| **Privacy reassurance** | Persistent, quiet line on Welcome and in Settings ▸ Privacy. | "Offline by design. No telemetry. Your data never leaves this machine." |
| **Quick-start / Help** | Help menu links to a short quick-start; no forced modal. "What's new" appears only after an update. | — |

**Anti-requirements:** no multi-step product tour modal; no "complete your profile"; no gating the sample experience behind a dialog. Returning users see the **Recent sessions** list, not onboarding.

### 6.3 Progressive competence
Onboarding is "complete" when the user has, in any order: opened a file, applied a fix, and exported. The app tracks this only to stop showing one-time hints — never transmitted (offline guarantee).

---

## 7. Feedback & system-status patterns

Visibility of status (P3) is the most-used heuristic in this product because work is asynchronous and files can be huge. Feedback is **proportional**: the bigger or riskier the operation, the more explicit the feedback.

| Operation class | Duration | Feedback pattern | Cancel? |
|-----------------|----------|------------------|---------|
| Instant (filter toggle, sort, select) | < 100 ms | Immediate UI change; no spinner | n/a |
| Short (debounced search, small fix) | 100 ms–1 s | Subtle inline progress / busy cursor only if > 500 ms | n/a |
| Streaming (parse, validate) | seconds–minutes | **Determinate status-bar progress + climbing counts + "still scanning…"**; results render incrementally | **Yes** (status bar) |
| Bulk fix / export | seconds | Determinate progress card/bar; on done → toast | **Yes** |
| Background (per-session) | varies | Per-tab activity chip; status bar shows active task | Yes |

**Status hierarchy (where status lives):**

1. **Status bar (global, persistent):** row count, issue count, dirty `*`, and the *active* task with progress and `Cancel`. The single source of "what's happening now".
2. **Inline (regional):** a region that is loading/erroring shows its own state (issue list streaming spinner, health "Calculating…", grid skeleton) so the user knows *which part* is busy.
3. **Toasts (transient):** completion of discrete actions (§14).

**Streaming honesty.** Because issues stream in, a partial list must never masquerade as final. Until the validate worker emits `finished`, the issue list shows a count badge with a live indicator and the text "still scanning…". When complete, the indicator stops and a final count is shown. This prevents the "I only have 12 issues" false relief that turns into "actually 3,420".

**Staleness.** After any edit, derived numbers that have not been recomputed are marked stale rather than silently wrong: the Health gauge shows a "may be outdated — Re-scan" hint and the affected dimension dims. Recognizing-not-recalling is preserved; the user always knows whether a number reflects current data.

---

## 8. Empty, loading, and error states (with copy)

Reference the global state conventions in [03-screens-and-layouts.md §15](03-screens-and-layouts.md#15-global-states--conventions). This section fixes the **copy and intent** for each. All copy follows §15 tone rules: plain, calm, specific, action-oriented, **never a stack trace**.

### 8.1 Empty states

| Context | Headline | Body / sub | Primary action(s) |
|---------|----------|------------|-------------------|
| First run / no session | "Let's clean some data." | "Drop a file here, or open one. Nothing leaves your computer." | Open File · Try sample data |
| Validation found nothing | "No issues found." | "Your data looks clean." | Export · Re-scan |
| Filters match nothing | "No issues match these filters." | — | Clear filters |
| Idempotent fix (no change) | "Nothing to change." | "These values are already correct." | (dismiss) |
| No recent sessions | "No recent sessions yet." | — | — |
| No duplicates | "No duplicates found." | "Every record looks unique." | (close review) |
| No plugins installed | "No plugins installed." | "Add plugins to extend rules and formats." | Open plugins folder |

Empty states are **never dead ends** — each offers the obvious next move (Nielsen #9/#10).

### 8.2 Loading / progress states

| Context | Pattern | Copy |
|---------|---------|------|
| Detecting format | brief spinner on Detected line | "Detecting format…" |
| Parsing (streaming) | grid skeleton + status-bar progress | "Reading rows… {n} so far" / "Reading {pct}%" |
| Validating (streaming) | issue list spinner + climbing count | "Scanning for issues… {n} found · still scanning…" |
| Large-file note (Import dialog) | inline note | "Large file — we'll stream it in the background. First issues appear within seconds." |
| Health computing | indeterminate gauge | "Calculating…" |
| Bulk fix applying | progress bar | "Applying fix to {n} values…" |
| Exporting | progress bar | "Writing {filename}… {pct}%" |

Progress is **determinate wherever a total is known**; counts are shown so the user can gauge scale. Every long operation exposes `Cancel`; cancellation is cooperative and leaves the dataset in its pre-operation state.

### 8.3 Error states (copy = cause + next step)

Errors are translated from typed domain exceptions ([../02-architecture/07-error-handling-and-logging.md](../02-architecture/07-error-handling-and-logging.md)) at the service boundary. The UI shows **what happened, why (plainly), and what to do** — with an expandable **Details** for the technical text and a guarantee that the full trace is in the log, not the dialog.

| Failure | Headline | Plain explanation | Suggested action | Surface |
|---------|----------|-------------------|------------------|---------|
| Unsupported format | "We can't open this file type." | "Import Doctor reads CSV, TSV, Excel, JSON, and XML." | "Convert it to one of these and try again." | Blocking dialog |
| Parse fails with chosen options | "This file didn't parse cleanly." | "The delimiter or encoding may be different than detected." | "Try semicolon delimiter or a different encoding." (Import preview) | Inline in Import dialog; Import disabled until resolvable |
| Wrong/locked Excel sheet | "We couldn't read that sheet." | "The sheet may be empty or protected." | "Pick another sheet, or save it as CSV." | Inline |
| File moved/locked on reopen | "That file isn't where we left it." | "It may have moved, been renamed, or be open elsewhere." | "Locate the file" / "Remove from recents". | Dialog |
| Out of memory / very large | "This file is larger than expected." | "We'll switch to disk-backed streaming, which is slower." | "Continue" / "Cancel". | Dialog |
| A single rule errored | "One check couldn't finish." | "{Rule name} was skipped; other results are unaffected." | "Retry check" | Non-blocking inline note in that rule's group |
| Export path not writable | "We couldn't save there." | "That folder may be read-only or full." | "Choose another location." | Inline in Export dialog |
| Plugin failed to load | "A plugin didn't load." | "{Plugin} was skipped so the app stays stable." | "View logs" / "Disable". | Plugin manager, isolated |
| Crash recovery available | "We recovered your last session." | "Import Doctor closed unexpectedly. Your staged fixes were saved." | "Restore" / "Start fresh". | Startup dialog |

**Error copy rules:** lead with the user's situation, not our internals; never blame the user ("you entered…" → "this file…"); one clear primary action; technical detail is opt-in. See §15 for full tone.

---

## 9. Safe-fix: preview-before-commit UX

Safe-fix is the product's central trust contract and the experiential expression of P1. It rests on the staging model in [../03-engine/06-fix-engine.md](../03-engine/06-fix-engine.md) and the diff in [06-diff-viewer-ui.md](06-diff-viewer-ui.md) / [../03-engine/08-diff-engine.md](../03-engine/08-diff-engine.md).

### 9.1 The contract (stated to the user)
1. The **original file is never changed.** (Stated on first export and in Help.)
2. Every fix is **staged** first — provisional, visible, reversible.
3. You **see the change before it counts** (old → new, or a full diff for bulk).
4. You **apply or discard** explicitly.
5. **Undo** reverses anything, even after you think you're done.

### 9.2 Single-fix flow
Selecting an issue loads an **inline diff preview** beside the grid: `old → new`, the rule's reasoning ("Why flagged?"), and `[Accept] [Skip]`. Accepting stages a `FixCommand`; the cell gets a **staged marker**, the issue clears (or moves to a "fixed" state), Health updates, and a history entry appears. No modal — single fixes are low-risk and high-frequency, so they must be near-instant and keyboard-drivable (`Enter` accept, `Esc`/`→` skip).

### 9.3 Bulk-fix flow (preview is mandatory)

```mermaid
flowchart TD
    A[Choose bulk fix - shows affected count N] --> B[Open preview]
    B --> C[Diff: sample of changes + 'About to change N values across M rows']
    C --> D{N over confirm threshold?}
    D -- Yes --> E[Explicit confirm with count restated]
    D -- No --> F[Apply enabled directly]
    E --> G[Apply as ONE undoable transaction]
    F --> G
    G --> H[Progress if large - cancelable]
    H --> I[Toast: 'Fixed N values. Undo Ctrl+Z' + Health update]
```

### 9.4 Staging visibility & commit
- Staged cells are visually distinct (token-defined, colorblind-safe — [02-design-system-and-theming.md](02-design-system-and-theming.md)) and the tab shows dirty `*`.
- **Apply** and **Discard** are always reachable; closing a dirty session prompts.
- Export implicitly applies staged fixes to the *output* (never the source) and can include a change-log — the permanent record of what treatment was given.

**Why preview, always, for bulk:** a single wrong bulk fix can corrupt thousands of cells. The affected-count + diff + (over-threshold) confirmation makes the blast radius legible *before* it happens (Nielsen #5). The cost — one extra glance — is trivial against the risk it prevents.

---

## 10. Undo discoverability

Undo is useless if users don't believe it's there. We make the safety net **felt, not just present**.

| Discoverability layer | Mechanism |
|-----------------------|-----------|
| **Teach at first use** | First staged fix → toast "Fixed 1 value. Undo with Ctrl+Z." (§6) |
| **Standard shortcuts** | `Ctrl+Z` / `Ctrl+Y` everywhere ([04-keyboard-shortcuts.md](04-keyboard-shortcuts.md)); users try these reflexively. |
| **Always-visible controls** | Undo/Redo buttons in the toolbar; disabled-with-tooltip when at stack ends ("Nothing to undo"). |
| **Inline on the action** | Completion toasts for fixes carry an **Undo** action button (one click reverses the just-done thing). |
| **The history pane** | Action History dock ([03-screens-and-layouts.md §8](03-screens-and-layouts.md#8-action-history-pane)) renders the full stack with labels + affected counts and supports **jump-to-state** — the "applied steps" model users know from Power Query, made reversible. |
| **Bulk = one entry** | A bulk fix is one labeled, undoable transaction, so undoing it is one obvious step, not 3,000. |

**Discoverability copy:** Undo entries are labeled in user terms — "Standardize dates (18)", "Trim whitespace (40)", "Edit cell R3/name" — so the history reads like a plain narrative of what was done. After undo, a toast confirms ("Reverted: Standardize dates (18). Redo Ctrl+Y.") closing the loop and teaching redo.

**Persistence:** the fix journal is part of the session and survives reopen / crash recovery ([../02-architecture/08-crash-recovery.md](../02-architecture/08-crash-recovery.md)), so "undo even after you think you're done" holds across restarts within a session.

---

## 11. Bulk-fix confirmation UX

Bulk fixes deliver the product's core value (fixing thousands of issues in one move) and carry its core risk. The confirmation UX scales with blast radius — *cheap when safe, deliberate when dangerous* — so we neither nag nor surprise.

| Blast radius | Confirmation | Rationale |
|--------------|--------------|-----------|
| Tiny (≤ threshold, low default e.g. ≤ 50, configurable) | Preview shown; **Apply** directly, no extra dialog | Don't tax routine actions |
| Large (> threshold) | Preview **plus** an explicit confirm that **restates the count** and the rule | Make scale conscious (Nielsen #5) |
| Destructive shape (row removal, duplicate resolution, merges) | Always confirm regardless of count; name the irreversible-feeling action and remind it's undoable | Removal *feels* permanent even though it's staged/undoable |
| "Fix All Suggested" (multiple rule families at once) | Confirm with a **per-fix breakdown** (each fix + its count) and a way to **deselect** specific fixes before applying | The user must see *what bundle* they're accepting |

**Confirmation content (always):**
- The **action** in plain words ("Standardize dates → ISO").
- The **scope**: "About to change {N} values across {M} rows" (and groups for duplicates).
- A **diff sample** so the change is concrete, not abstract.
- The **reassurance**: "This is one step you can undo."
- Primary `Apply`, secondary `Cancel`; threshold is user-tunable in Settings ▸ Fixes.

**Copy example (over-threshold):**
> **Apply "Standardize dates → ISO"?**
> About to change **1,840 values** across **1,840 rows**.
> Preview shows the first 50 changes below. This is one step you can undo.
> [Cancel] [Apply]

**Selective bulk:** for "Fix All Suggested", each suggested fix is a checkbox row with its count; the user can uncheck the one they distrust (e.g. Maya unchecking "Fill missing amount with 0") without abandoning the others. This preserves user control while keeping the one-click ideal for those who want it.

---

## 12. Triage workflow for thousands of issues

The defining scale challenge: a 1M-row file can yield tens of thousands of issues. Triage must let a user go from *overwhelmed* to *done* without reading every issue. The strategy is **collapse → prioritize → act in batches → drill in only when needed.**

```mermaid
flowchart LR
    A[Thousands of issues stream in] --> B[Group by rule - collapsed - counts visible]
    B --> C[Sort by severity then row]
    C --> D{Strategy}
    D -->|Batch| E[Pick a rule group -> Fix all of this rule -> preview -> apply]
    D -->|Dimension| F[Click weak Health dimension -> filtered to its issues]
    D -->|Search| G[Ctrl+F / search to find specific rows or values]
    D -->|Inspect| H[Expand group -> select issue -> grid + diff]
    E --> I[Group shrinks - count drops - Health rises]
    F --> H
    G --> H
    H --> I
    I --> J{Issues remain?}
    J -- Yes --> D
    J -- No --> K[Clean]
```

### 12.1 Triage affordances

| Tool | Purpose | UX detail |
|------|---------|-----------|
| **Group by rule/column/severity** | Turn N issues into a handful of *kinds* | Default group = Rule; collapsed parents with counts; lazy-built children (virtualized). The user reasons about *categories*, not rows. |
| **Severity-first ordering** | Tackle blockers before cosmetics | Default sort severity → row; Errors (will break downstream) before Warnings before Info. |
| **Filter chips** | Narrow the working set, visibly | Active filters shown as removable chips ("Error ✕", "column: date ✕") with `[clear]`; state is always legible (recognition). |
| **Health drill-down** | Start from the worst dimension | Clicking a dimension filters to its contributing issues — a guided "fix what matters most" path. |
| **Batch action** | Resolve a whole category at once | "Fix all of this rule" from a group header → preview → apply (one transaction). This is where scale collapses. |
| **Search / go-to** | Find a known needle | `Ctrl+F` over messages/locations; palette `@` go-to issue, `:` go-to row. |
| **Defer (Ignore/Skip)** | Set aside the ambiguous | Ignored issues mute (not vanish), stay countable, and can be revisited; nothing is silently dropped. |
| **Streaming triage** | Start before scan ends | The user can act on visible issues while more stream in; counts update live (§7). |

### 12.2 Pagination vs infinite scroll
Per research, true infinite scroll disorients when users need specific records. We use **virtualized scrolling within bounded, counted groups** plus explicit jump/search — the user always has a sense of position and total ("Invalid date format — 18"), never an endless undifferentiated feed.

### 12.3 The "done" signal
Triage ends with an unambiguous state: groups empty out, counts hit zero, the success empty state appears ("No issues found"), and Health goes green. The user should *feel* finished, not wonder if more is lurking.

---

## 13. Health-score comprehension

The health score is the product's at-a-glance verdict and motivator. It must be **trusted, understood, and actionable** — a number nobody understands is worse than no number. Engine in [../03-engine/05-health-score.md](../03-engine/05-health-score.md).

| Comprehension need | UX response |
|--------------------|-------------|
| *What does this number mean?* | A single 0–100 with a familiar color band (red < 50, amber 50–79, green ≥ 80). Color carries meaning **and** the number is always shown (never color alone — accessibility). |
| *What's it made of?* | Per-dimension bars (Completeness, Validity, Uniqueness, Consistency, Accuracy, Timeliness), each labeled with its own score. |
| *What does each dimension mean?* | Hover/focus tooltip with a plain definition **and its weight** ("Uniqueness: are records free of duplicates? Weight 20%"). |
| *Is it improving?* | A delta vs the previous validate ("▴ +6") and an in-session sparkline trend — turns cleaning into visible progress (motivation). |
| *How do I improve it?* | Click a dimension → Issue Explorer filters to its contributing issues. The score is a **launchpad**, not a verdict. |
| *Is this current?* | Stale badge after edits until re-validate (§7). |

**Comprehension guardrails:**
- The score never moves without an explanation the user could find (a fix changed it, a re-scan changed it).
- A perfect 100 is reachable and clearly celebrated; an impossible-to-improve score would breed distrust.
- Dimension definitions use the user's words ("free of duplicates", "values match the expected format"), not statistical jargon.

---

## 14. Notifications & toasts

Import Doctor is offline and single-user, so notifications are **in-app, transient, and quiet** — no push, no badges, no nagging.

| Type | Trigger | Behavior | Action |
|------|---------|----------|--------|
| **Success toast** | Fix applied, bulk fix done, export done, schema saved | Auto-dismiss (~5 s); bottom corner; non-blocking | Optional inline action: **Undo** (fixes), **Reveal/Open** (export) |
| **Info toast** | Sample data loaded, profile saved, validation finished | Auto-dismiss; quiet | Optional context action |
| **Warning toast** | Non-fatal skip (a rule/plugin skipped) | Slightly longer dwell; color-coded | "View logs" |
| **Persistent banner** | Recoverable error in a region, stale data, large-file mode | Stays until resolved/dismissed; inline in the region | Retry / Re-scan / Details |
| **Blocking dialog** | Only for commitment/destructive/unrecoverable (see §8.3, §11) | Modal; requires a choice | Primary + Cancel |

**Toast rules:** at most one stack, newest on top, max ~3 visible (older collapse); never cover the active work area or the primary action; every toast is dismissible and `Esc`-clearable; respect reduced-motion (fade, not slide, when set). Toasts **inform**, they never *require* — anything requiring a decision is a banner or dialog, not a toast.

---

## 15. Micro-copy & tone guidelines

**Voice:** a calm, competent colleague — the "doctor" who explains plainly and never panics. Professional, warm, concise. American English.

### 15.1 Principles

| Do | Don't |
|----|-------|
| Use plain words ("couldn't open", "didn't parse cleanly") | Expose jargon or stack traces ("UnicodeDecodeError", "NoneType") |
| Lead with the user's situation | Lead with our internals |
| Name a next step | Leave a dead end |
| Be specific ("Try semicolon delimiter") | Be vague ("An error occurred") |
| Stay neutral about the data | Blame the user ("You entered an invalid…") |
| Reassure on safety ("one step you can undo") | Imply permanence/danger where none exists |
| Keep it short; one idea per line | Write paragraphs in dialogs |

### 15.2 Terminology (canonical — match the glossary)
Use: **issue** (detected problem), **rule** (detector), **fixer** (repairer), **fix / change** (a reversible edit), **staged** (uncommitted), **session**, **profile**, **schema**, **health score**, **plugin**. Surface terms: **row / column / cell / sheet** (not field/record, except "duplicate records" where natural). Never surface internal type names (`FixCommand`, `Dataset`) to users.

### 15.3 Patterns

- **Issue messages** describe the problem in the data, plainly, with the value when helpful: "This date isn't recognized: '13/13/2026'." / "This required value is empty." / "This looks like a duplicate of row 3."
- **Suggested fixes** state the transform: "Standardize to 2026-03-04" / "Trim extra spaces" / "Title-case to 'Acme'".
- **"Why flagged?"** gives a one-sentence rationale + (if relevant) the rule's expectation: "Dates should be YYYY-MM-DD so they sort and import correctly."
- **Buttons** are verbs for the actual action: "Import", "Apply", "Export", "Restore", "Locate the file" — not "OK". Pair with a clear "Cancel".
- **Counts** are human: "1,840 values across 1,840 rows" with locale grouping.
- **Empty states** are encouraging, not apologetic: "Your data looks clean." not "No data to display."
- **Errors** follow *situation → plain cause → next step* (§8.3), with technical detail behind "Details" only.
- **Privacy** stated proactively and plainly: "Offline by design. No telemetry."

### 15.4 Capitalization & punctuation
Sentence case for messages and most labels; Title Case only for proper feature names and menu items per platform convention. No trailing exclamation except genuine celebration ("All issues resolved."). No ALL-CAPS shouting.

---

## 16. Keyboard-first interaction philosophy

Power users (analysts, consultants) and accessibility users both demand full keyboard operability; it also makes the app faster for everyone. The commitment: **anything the mouse can do, the keyboard can do — and the fast path is keyboard.** Canonical bindings in [04-keyboard-shortcuts.md](04-keyboard-shortcuts.md); a11y focus model in [05-accessibility.md](05-accessibility.md).

### 16.1 Tenets
1. **No mouse-only actions.** Every command has a menu entry and (where frequent) a shortcut; no action is reachable solely via hover/right-click.
2. **The command palette is the keyboard home.** `Ctrl+Shift+P` runs any command (showing its current shortcut, teaching by exposure); `Ctrl+P` quick-opens; `@`/`:` jump to issue/row. Recall-free access to the entire app.
3. **Logical, visible focus.** A predictable tab order across docks; focus is always visibly indicated; `F6`/dock shortcuts cycle major regions; `Esc` exits overlays.
4. **Triage without the mouse.** Arrow keys navigate the issue list and grid; `Enter` accepts the suggested fix; `→`/`Esc` skips; expand/collapse groups with arrows; `Ctrl+F` searches. A whole file can be triaged from the keyboard.
5. **Standard, remappable, persisted.** Conventional defaults (`Ctrl+O/S/E/Z/Y/F`); fully remappable and saved ([../02-architecture/10-configuration.md](../02-architecture/10-configuration.md)); conflicts surfaced on remap.
6. **Shortcuts are discoverable.** Shown in menus, in palette results, and in tooltips — so recognition replaces memorization.

### 16.2 Keyboard happy path (zero mouse)
`Ctrl+O` open → `Enter` accept detected import → (results stream) → `Ctrl+Shift+P` "Fix All Suggested" `Enter` → review preview → `Enter` apply → `Ctrl+E` export → `Enter`. The entire core loop is achievable without touching the mouse, which is also the fastest path for experts and the only path for some assistive-tech users.

---

## 17. Usability testing plan & success criteria

Testing validates the experience claims above against real persona behavior. It runs in waves aligned to delivery ([../08-delivery/04-release-roadmap.md](../08-delivery/04-release-roadmap.md)).

### 17.1 Methods

| Wave | When | Method | Participants | Goal |
|------|------|--------|--------------|------|
| W0 Heuristic eval | Pre-prototype | Expert review vs §1 matrix | 2–3 evaluators | Catch heuristic violations early/cheap |
| W1 Formative | Interactive prototype | Moderated think-aloud, 5/persona | Accountant, HR, analyst, consultant, SBO | Find flow/comprehension breakdowns |
| W2 Task-based | Beta build | Moderated, scenario tasks + metrics | 5–8 per priority persona | Measure success criteria (§17.3) |
| W3 Accessibility | Beta build | Keyboard-only + screen-reader audit (WCAG) | A11y specialist + AT users | Verify §16 / [05-accessibility.md](05-accessibility.md) |
| W4 Longitudinal | Post-GA | Diary / repeat-use (opt-in, offline-respecting) | Volunteer power users | Validate efficiency gains over time |

### 17.2 Core test tasks (mapped to the master journey)
1. **Open & orient:** open a provided dirty file; describe what you see (mental-model check).
2. **First fix:** fix one date issue; *then find how to undo it* (undo discoverability).
3. **Triage at scale:** with ~5,000 issues, "get the file ready to import" (strategy emergence — do they batch?).
4. **Bulk + safety:** apply a bulk fix; explain what's about to change and whether the original file is affected (safe-fix comprehension).
5. **Health:** "Which problem should you fix first?" using only the health panel (drill-down comprehension).
6. **Reject a suggestion:** decline one suggested fix while accepting others (control).
7. **Export:** produce a clean file and an audit trail of changes.
8. **Recovery:** (W3) keyboard-only completion of tasks 1–7.

### 17.3 Success criteria

| Dimension | Metric | Target |
|-----------|--------|--------|
| Task success | First-time completion of the master journey unaided | ≥ 90% across personas |
| Time on task | Sample-data full loop, first session | ≤ 5 min median |
| Comprehension | Correctly explains "original file is not changed" after a bulk fix | ≥ 95% |
| Undo discoverability | Finds undo within 10 s in Task 2, unprompted | ≥ 90% |
| Triage efficiency | Uses a batch/group strategy (not one-by-one) in Task 3 | ≥ 80% |
| Health comprehension | Correctly picks the worst dimension and drills in (Task 5) | ≥ 85% |
| Error recovery | Recovers from an injected parse error using the on-screen guidance | ≥ 85% |
| Error legibility | Rates error messages "clear / actionable" (post-task) | ≥ 4.2 / 5 |
| Confidence/trust | "I trust this tool with my data" (post-session) | ≥ 4.3 / 5 |
| Accessibility | Keyboard-only completion of master journey; no critical WCAG AA blockers | 100% / 0 blockers |
| Streaming clarity | Recognizes a partial issue list is "still scanning" | ≥ 90% |
| SUS | System Usability Scale, W2 | ≥ 80 (top quartile) |

### 17.4 Instrumentation note
Because the product is offline with **no telemetry** ([../02-architecture/11-security-and-privacy.md](../02-architecture/11-security-and-privacy.md)), usability metrics are gathered **only in moderated/opt-in studies** — never via shipped tracking. Findings feed a prioritized fix backlog; severity uses Nielsen's 0–4 scale, and any "catastrophic" (4) issue blocks release.

---

## 18. Open questions & future

- **Mapping step for rigid targets.** Should column→schema mapping graduate from an L2 panel to a light optional wizard for consultant-heavy workflows, without re-introducing rigid-importer anti-patterns? (Test in W2.)
- **Undo branching / checkpoints.** Linear undo ships in MVP ([../03-engine/07-undo-redo.md](../03-engine/07-undo-redo.md)); named checkpoints/snapshots are a candidate once demand is validated.
- **Health trend across sessions.** In-session sparkline ships; cross-session history would need persistence design that respects the offline/no-telemetry guarantee.
- **Guided "fix tour".** An optional mode that walks a novice rule-group by rule-group — only if W1/W2 show users stall at the triage step.
- **Localization.** Micro-copy (§15) is English v1; the tone rules and externalized strings are designed to localize, but locale-specific number/date defaults in Import already matter (test with finance personas).
- **Duplicate field-merge UX.** MVP ships detection + keep-one; the per-field merge experience (§5.2 HR) is specified but its interaction details warrant dedicated testing.

---

*This specification governs interaction intent. For pixel/structure decisions defer to [03-screens-and-layouts.md](03-screens-and-layouts.md) and [02-design-system-and-theming.md](02-design-system-and-theming.md); for wiring defer to [01-ui-architecture.md](01-ui-architecture.md).*
