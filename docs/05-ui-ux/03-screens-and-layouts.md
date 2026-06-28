# Screens and Layouts

**Document:** 05-ui-ux/03-screens-and-layouts.md
**Status:** Draft v1.0
**Last updated:** 2026-06-28
**Related:** [01-ui-architecture.md](01-ui-architecture.md), [02-design-system-and-theming.md](02-design-system-and-theming.md), [04-keyboard-shortcuts.md](04-keyboard-shortcuts.md), [05-accessibility.md](05-accessibility.md), [06-diff-viewer-ui.md](06-diff-viewer-ui.md), [../03-engine/05-health-score.md](../03-engine/05-health-score.md), [../03-engine/06-fix-engine.md](../03-engine/06-fix-engine.md), [../04-plugins/01-plugin-architecture.md](../04-plugins/01-plugin-architecture.md)

## Purpose

This document specifies every screen and view in Import Doctor with ASCII wireframes, behavior, key interactions, and explicit states (loading / empty / error / success). It is the canonical reference for what each screen contains and how it behaves; the underlying widget/presenter wiring is in [01-ui-architecture.md](01-ui-architecture.md) and visual tokens in [02-design-system-and-theming.md](02-design-system-and-theming.md).

## Table of Contents

1. [Screen inventory & navigation map](#1-screen-inventory--navigation-map)
2. [Welcome / empty state + file drop](#2-welcome--empty-state--file-drop)
3. [Import / parse-options dialog](#3-import--parse-options-dialog)
4. [Main workspace](#4-main-workspace)
5. [Issue Explorer](#5-issue-explorer)
6. [Health Score panel](#6-health-score-panel)
7. [Bulk-action bar](#7-bulk-action-bar)
8. [Action History pane](#8-action-history-pane)
9. [Schema editor](#9-schema-editor)
10. [Duplicate review](#10-duplicate-review)
11. [Export dialog](#11-export-dialog)
12. [Settings / preferences](#12-settings--preferences)
13. [Plugin manager](#13-plugin-manager)
14. [Command palette](#14-command-palette)
15. [Global states & conventions](#15-global-states--conventions)

---

## 1. Screen inventory & navigation map

| # | Screen | Type | Entry |
|---|--------|------|-------|
| 1 | Welcome / empty state | Full view | App launch with no session |
| 2 | Import / parse options | Modal dialog | After choosing a file |
| 3 | Main workspace | Full view (per session tab) | After import completes |
| 4 | Issue Explorer | Dock panel | Always (within workspace) |
| 5 | Health Score | Dock panel | Always |
| 6 | Bulk-action bar | Inline bar | Within workspace |
| 7 | Action History | Dock panel | Always |
| 8 | Schema editor | Dock/tab + dialog | `Schema` menu |
| 9 | Duplicate review | Modal/full view | From duplicate issues |
| 10 | Export dialog | Modal dialog | `Ctrl+E` / Export |
| 11 | Settings / preferences | Modal dialog | `Ctrl+,` |
| 12 | Plugin manager | Modal dialog | `Tools ▸ Plugins` |
| 13 | Command palette | Overlay | `Ctrl+Shift+P` |

```
Launch ─► Welcome ─(drop/open file)─► Import Options ─► [parse worker] ─► Main Workspace
                                                                            │
   Command palette (Ctrl+Shift+P) overlays any screen ◄─────────────────────┤
                                                                            │
   Workspace ─► Issue Explorer / Health / History (docks)                   │
            ─► Duplicate Review (from dup issues)                           │
            ─► Schema Editor                                                │
            ─► Export Dialog ─► [export worker] ─► success toast            │
   Settings / Plugin Manager reachable from menus on any screen ◄───────────┘
```

## 2. Welcome / empty state + file drop

**Purpose:** Orient first-time users and provide the fastest path to opening a file. Doubles as the empty state when all sessions are closed.

```
┌──────────────────────────────────────────────────────────────────────┐
│  Import Doctor                                          [_] [□] [×]     │
├──────────────────────────────────────────────────────────────────────┤
│                                                                        │
│                         ╔════════════════════════╗                     │
│                         ║      ⤓  (drop icon)     ║                     │
│                         ║                         ║                     │
│                         ║  Drop a file here       ║                     │
│                         ║  or  [ Open File… ]     ║                     │
│                         ║                         ║                     │
│                         ║  CSV · TSV · XLSX · XLS ║                     │
│                         ║  · JSON · JSONL · XML   ║                     │
│                         ╚════════════════════════╝                     │
│                                                                        │
│   Recent sessions                         Quick start                  │
│   ┌──────────────────────────┐            • Open a file               │
│   │ q2_sales.csv   · 2d ago   │            • Review issues             │
│   │ employees.xlsx · 5d ago   │            • Fix & export             │
│   │ vendors.json   · 1w ago   │            [ Try sample data ]        │
│   └──────────────────────────┘                                        │
└──────────────────────────────────────────────────────────────────────┘
```

**Key interactions**

- Drag-and-drop onto the drop zone (whole window is a drop target; zone highlights on drag-enter). Multiple files queue multiple sessions.
- `Open File…` opens a native file dialog (`Ctrl+O`).
- Recent sessions list: click to reopen (restores parse options, fixes journal, filters); each row has hover actions (Open / Remove from list / Reveal in folder).
- `Try sample data` loads a bundled dirty fixture so users can explore immediately.

**States**

- **Default/empty:** as drawn.
- **Drag-over:** drop zone border becomes `border.focus`, fill `accent.subtle`, label "Release to import".
- **Invalid drag:** unsupported type → drop zone shows error tint + "Unsupported file type" hint; drop rejected.
- **Loading:** once a file is accepted and parse options confirmed, a determinate progress card replaces the drop zone (see §3 / §15).
- **No recents:** the Recent column shows a muted "No recent sessions yet."

## 3. Import / parse-options dialog

**Purpose:** Confirm/override detected parse settings before reading the file. Auto-detected values are pre-filled; the user can accept defaults in one keystroke.

```
┌─ Import options — q2_sales.csv ───────────────────────────────────────┐
│ Detected: CSV · UTF-8 · comma-delimited · has header        [auto ✓]  │
├───────────────────────────────────────────────────────────────────────┤
│ Format        [ CSV ▾ ]            Encoding   [ UTF-8 ▾ ]              │
│ Delimiter     [ , (comma) ▾ ]      Quote char [ " ▾ ]                 │
│ Header row    [✓] First row is header   Skip rows [ 0  ]             │
│ Decimal       [ . ▾ ]   Thousands [ , ▾ ]   Date hint [ auto ▾ ]    │
│                                                                       │
│ ── Preview (first 50 rows) ───────────────────────────────────────── │
│ ┌─────┬───────────┬──────────┬──────────┐                            │
│ │ id  │ name      │ amount   │ date      │                            │
│ ├─────┼───────────┼──────────┼──────────┤                            │
│ │ 1   │  Acme     │ 1,200.00 │ 03/04/26  │                            │
│ │ 2   │ Beta Inc  │ 980      │ 2026-03-05│                            │
│ └─────┴───────────┴──────────┴──────────┘                            │
│ ⓘ Preview updates as you change options.                              │
├───────────────────────────────────────────────────────────────────────┤
│ [ ] Apply a schema on import [ none ▾ ]      [ Cancel ]  [ Import ↵ ] │
└───────────────────────────────────────────────────────────────────────┘
```

Format-specific option groups appear conditionally: **XLSX/XLS** → sheet selector + used-range options; **JSON** → record path / JSON-Lines toggle / array-root; **XML** → record element XPath + namespace map.

**Key interactions**

- Every change re-runs a lightweight preview parse on a sample (worker; debounced).
- `Import` confirms and dispatches the full streaming parse to the `TaskManager`.
- Optionally bind a saved profile (rules/options) or a schema at import.

**States**

- **Detecting:** brief spinner on the "Detected" line while sniffing format/charset/dialect.
- **Preview error:** if the sample fails to parse with chosen options, the preview area shows a plain-language error and a hint (e.g. "Try semicolon delimiter"); `Import` disabled until resolvable.
- **Large file note:** if the file exceeds a size threshold, a note appears: "Large file — will stream in the background; first issues appear within seconds."

## 4. Main workspace

**Purpose:** The primary working surface for one session: see the data, see the issues, fix them, and watch quality improve.

```
┌─ Menu / Toolbar ──────────────────────────────────────────────────────┐
│ [Open][Save] | [Undo][Redo] | [Validate][Fix All] | [Schema][Export]   │
├───────────────────────────────────────────────────────────────────────┤
│ Tabs: [ q2_sales.csv * ] [ employees.xlsx ] [ + ]                      │
├──────────────┬──────────────────────────────────────────┬─────────────┤
│ ISSUE        │  Bulk: [Fix All ▾] selected:0  [filter chips…]          │
│ EXPLORER     │ ┌──────────────────────────────────────┐ │ HEALTH      │
│ [search…]    │ │ id │ name     │ amount │ date         │ │  ╭─────╮    │
│ ▾Severity    │ ├────┼──────────┼────────┼──────────────┤ │  │ 78  │    │
│  ☑ Error 12  │ │ 1  │  Acme    │1,200.00│ 03/04/26  ⚠ │ │  ╰─────╯/100│
│  ☑ Warn 40   │ │ 2  │ Beta Inc │ 980    │ 2026-03-05  │ │ Complete 92 │
│  ☑ Info 8    │ │ 3  │ acme     │ -      │ 13/13/2026 ✕│ │ Valid    71 │
│ ▾Rule        │ │ …  │          │        │             │ │ Unique   80 │
│  …           │ └──────────────────────────────────────┘ │ Consist. 88 │
│              │ ── Diff preview (selected issue) ───────  │ Accuracy 65 │
│  issue list… │  03/04/26  →  2026-03-04   [Accept][Skip] │ ───────────  │
│              │                                           │ HISTORY     │
│              │                                           │ • Trim ws…  │
└──────────────┴──────────────────────────────────────────┴─────────────┘
│ Status: Rows 1,024,000 | Issues 3,420 | [▓▓▓░░ 62%] Validating [Cancel]│
└───────────────────────────────────────────────────────────────────────┘
```

**Regions:** menu/toolbar, session tabs, Issue Explorer dock (left), central data grid + bulk bar + inline diff preview, Health dock + Action History dock (right), status bar.

**Key interactions**

- Selecting an issue in the explorer scrolls the grid to and highlights the affected cell, and loads the inline diff preview for that change.
- In-grid editing creates a `FixCommand` via `FixService` (never mutates source); the edited cell shows a staged marker.
- `Validate` (re-run) and `Fix All` dispatch workers; results stream into the issue list and update Health live.
- Status bar shows the active task's progress + `Cancel`; per-session background tasks show as chips.

**States**

- **Loading (initial parse/validate):** grid shows a sampled first-rows skeleton; issue list shows a streaming spinner with running count; Health shows "Calculating…".
- **Empty (no issues):** issue list shows a success empty state — "No issues found. Your data looks clean." with `Re-scan` and `Export` actions; Health gauge green.
- **Empty (filtered to nothing):** "No issues match these filters" + `Clear filters`.
- **Error:** parse/validate failure surfaces as a non-blocking banner above the grid with `Details` and `Retry`; partial results (if any) remain.
- **Dirty:** unsaved staged changes mark the tab with `*` and enable Apply/Discard affordances.

## 5. Issue Explorer

**Purpose:** Triage thousands of issues efficiently via virtualized list, filter chips, grouping, and search.

```
┌─ Issue Explorer ──────────────────────────────┐
│ [🔍 search issues…              ] [group: Rule ▾]│
│ Active filters: (Error ✕)(column: date ✕) [clear]│
├───────────────────────────────────────────────┤
│ ▾ Invalid date format (rule: date.format)  18  │
│   ✕ Row 3   date   "13/13/2026"  → 2026-…   ▸  │
│   ✕ Row 51  date   "03/04/26"    → 2026-…   ▸  │
│ ▾ Missing required value (rule: required)   12  │
│   ✕ Row 3   amount  (empty)      → 0?        ▸  │
│ ▾ Inconsistent casing (rule: text.case)     40  │
│   △ Row 3   name    "acme"       → "Acme"    ▸  │
│   …  (virtualized — only visible rows built)    │
└───────────────────────────────────────────────┘
```

**Columns (flat mode):** Severity icon, Rule, Message, Location (row/col), Suggested fix, Status. **Group mode:** collapsible parents (by Rule / Column / Severity) with counts; lazy-built children.

**Key interactions**

- Virtualized scrolling (model/view) handles very large issue counts smoothly.
- Filter chips toggle severity/rule/column/status; free-text search filters Message/location (debounced).
- `group:` selector switches grouping; expand/collapse with arrow keys.
- Per-issue row actions (hover or context menu): Fix this, Fix all of this rule, Ignore, Go to cell, Explain ("Why flagged?").
- Multi-select (Shift/Ctrl) enables batch actions in the bulk bar.

**States:** loading (streaming, count climbing) · empty (no issues / filtered-empty) · error (a rule failed — inline note in its group). Full keyboard map in [04-keyboard-shortcuts.md](04-keyboard-shortcuts.md).

## 6. Health Score panel

**Purpose:** One glanceable quality number plus per-dimension breakdown and drill-down. Backed by the engine in [../03-engine/05-health-score.md](../03-engine/05-health-score.md).

```
┌─ Health Score ─────────────────┐
│        ╭───────────╮            │
│        │    78     │  /100      │  ← gauge: red<50, amber 50-79, green≥80
│        ╰───────────╯  ▴ +6      │  ← delta since last validate (sparkline)
│ Completeness  ▓▓▓▓▓▓▓▓▓░ 92     │
│ Validity      ▓▓▓▓▓▓▓░░░ 71     │
│ Uniqueness    ▓▓▓▓▓▓▓▓░░ 80     │
│ Consistency   ▓▓▓▓▓▓▓▓▓░ 88     │
│ Accuracy      ▓▓▓▓▓▓░░░░ 65     │
│ Timeliness    ▓▓▓▓▓▓▓▓▓▓ 100    │
│ ⓘ Click a dimension to filter   │
└────────────────────────────────┘
```

**Key interactions:** clicking a dimension filters the Issue Explorer to issues contributing to that dimension; hover shows the dimension definition + weight; the sparkline shows the trend across validation runs in this session.

**States:** calculating (animated/indeterminate gauge, "Calculating…") · computed · stale (after edits, before re-validate, shows a "may be outdated — Re-scan" hint).

## 7. Bulk-action bar

**Purpose:** Apply a fix across all matching issues with a previewed, confirmed, reversible operation.

```
┌────────────────────────────────────────────────────────────────────┐
│ [ Fix All Suggested ▾ ]   Selected: 24   |  [Trim whitespace]       │
│  ▾  Trim whitespace (40)                                             │
│     Standardize dates → ISO (18)                                     │
│     Fill missing amount with 0 (12)                                  │
│     Remove duplicate rows (7 groups)                                 │
└────────────────────────────────────────────────────────────────────┘
```

**Key interactions**

- Each suggested bulk fix shows its affected count.
- Choosing one opens a **preview** (diff + "About to change N values across M rows") before commit — see [../03-engine/06-fix-engine.md](../03-engine/06-fix-engine.md) and [06-diff-viewer-ui.md](06-diff-viewer-ui.md).
- One bulk fix = one undoable transaction (Action History).
- Confirmation required when changes exceed a configurable threshold.

**States:** idle (no suggestions → bar hidden/disabled) · preview-open · applying (progress, cancelable) · applied (toast + Health update).

## 8. Action History pane

**Purpose:** Visualize the undo/redo stack and jump to any prior state. Backed by [../03-engine/07-undo-redo.md](../03-engine/07-undo-redo.md).

```
┌─ Action History ───────────────┐
│ ● Current                       │
│ │ ▸ Standardize dates (18)  ⤺   │
│ │ ▸ Trim whitespace (40)    ⤺   │
│ │ ▸ Edit cell R3/name       ⤺   │
│ ○ Imported q2_sales.csv         │
│ [ Undo ⌃Z ]  [ Redo ⌃Y ]        │
└────────────────────────────────┘
```

**Key interactions:** each entry labels the action + affected count; clicking an entry jumps the dataset to that state (undo/redo to that point); bulk ops appear as a single grouped entry. **States:** empty (only "Imported …") · normal · at-oldest/at-newest (Undo/Redo disabled accordingly).

## 9. Schema editor

**Purpose:** Define, import, infer, and edit a `Schema` to validate the dataset against (column name, type, required, constraints). See [../03-engine/04-schema-validation.md](../03-engine/04-schema-validation.md).

```
┌─ Schema editor — q2_sales ────────────────────────────────────────────┐
│ [Infer from data] [Import JSON…] [Export JSON…]            Schema: ✎    │
├──────┬─────────┬──────────┬──────────────────────────────┬────────────┤
│ Col  │ Type    │ Required │ Constraints                   │ Unique     │
├──────┼─────────┼──────────┼──────────────────────────────┼────────────┤
│ id   │ integer │   ☑      │ range: ≥1                     │   ☑        │
│ name │ string  │   ☑      │ regex: ^[A-Za-z ]+$           │   ☐        │
│ amt  │ decimal │   ☑      │ range: 0–1,000,000            │   ☐        │
│ date │ date    │   ☑      │ format: YYYY-MM-DD            │   ☐        │
│ [+ add column]                                                         │
├───────────────────────────────────────────────────────────────────────┤
│ Mapping: dataset "amount" → schema "amt"   [auto-match] [edit…]        │
│                                   [ Validate against schema ]  [ Save ] │
└───────────────────────────────────────────────────────────────────────┘
```

**Key interactions:** infer a draft schema from a sample; edit types/constraints inline; map dataset columns to schema columns (auto + manual); save/load schema JSON; run validation against schema (emits typed issues into the Issue Explorer).

**States:** no schema (prompt to Infer/Import) · editing (dirty marker) · validating · invalid-schema (inline errors on offending rows, e.g. conflicting constraints).

## 10. Duplicate review

**Purpose:** Review duplicate groups (exact + fuzzy) and resolve them (keep one / merge). See [../03-engine/03-duplicate-detection.md](../03-engine/03-duplicate-detection.md).

```
┌─ Duplicate review ────────────────────────────────────────────────────┐
│ Match: [exact ▾] keys:[name,email]  fuzzy threshold [▓▓▓░ 0.85]  84 grp│
├──────────────────────┬────────────────────────────────────────────────┤
│ Groups (84)          │ Group 12 · 3 records · confidence 0.92          │
│ ▸ Acme (3)  0.92  ●  │  keep │ name      │ email          │ amount     │
│ ▸ Beta (2)  1.00  ●  │   ◉   │ Acme      │ a@acme.com     │ 1,200      │
│ ▸ …                  │   ○   │ acme      │ a@acme.com     │ 1,200      │
│                      │   ○   │ ACME Inc  │ a@acme.com     │ 1,180      │
│                      │  per-field: [name: Acme ▾][amount: 1,200 ▾]     │
│ [Auto-resolve all ▾] │  [ Keep selected ]  [ Merge → ]  [ Skip ]       │
└──────────────────────┴────────────────────────────────────────────────┘
```

**Key interactions:** browse groups (representative row + confidence badge); pick the record to keep or merge per-field; auto-resolve by rule (e.g. latest timestamp / highest completeness); batch-apply across groups (each resolution is an undoable fix). MVP ships detection+grouping+keep-one; field-merge UI is the documented capability.

**States:** scanning (progress) · no duplicates (success empty) · reviewing · resolved (group collapses/checks off).

## 11. Export dialog

**Purpose:** Write the cleaned (staged-applied) dataset to a chosen format with options; optionally export a change-log. See [../03-engine/10-export-engine.md](../03-engine/10-export-engine.md).

```
┌─ Export ──────────────────────────────────────────────────────────────┐
│ Format   [ CSV ▾ ]     Profile [ default ▾ ] [save profile…]          │
│ ── CSV options ──────────────────────────────────────────────────────  │
│ Delimiter [ , ▾ ]   Encoding [ UTF-8 ▾ ]   Quote [ minimal ▾ ]        │
│ Line ending [ LF ▾ ]   [✓] Write header                              │
│ Destination [ /home/…/q2_sales_clean.csv        ] [Browse…]          │
│ [✓] Also export change-log  ( q2_sales_changes.csv )                  │
│ [ ] Include only fixed rows                                           │
│ ── Preview (first rows of output) ──────────────────────────────────  │
│ id,name,amount,date                                                   │
│ 1,Acme,1200.00,2026-03-04                                            │
├───────────────────────────────────────────────────────────────────────┤
│                                          [ Cancel ]   [ Export ↵ ]    │
└───────────────────────────────────────────────────────────────────────┘
```

Format switches the options group (XLSX → sheet name; JSON → shape/JSON-Lines; XML → element mapping). Export profiles are saveable/loadable.

**Key interactions:** choose format/options; live output preview; pick destination (remembers last folder); optional change-log + filtered export; `Export` streams to disk on a worker.

**States:** configuring · exporting (progress, cancelable) · success (toast + Reveal/Open) · error (plain-language failure + Retry; partial temp file cleaned up via atomic temp+rename).

## 12. Settings / preferences

**Purpose:** App-wide configuration. Categorized, searchable.

```
┌─ Preferences ─────────────────────────────────────────────────────────┐
│ [🔍 search settings…]                                                  │
│ ┌───────────────┬─────────────────────────────────────────────────┐  │
│ │ Appearance    │ Theme    [ System ▾ ]  [✓] Follow OS             │  │
│ │ Editor/Grid   │ Density  [ Comfortable ▾ ]                       │  │
│ │ Validation    │ Font scale  [▓▓▓░ 1.0×]                          │  │
│ │ Fixes         │ [✓] Reduced motion   [ ] Pattern fill           │  │
│ │ Keyboard      │                                                 │  │
│ │ Privacy       │ ── Privacy ──                                   │  │
│ │ Updates       │ [ ] Check for updates on launch (off by default)│  │
│ │ Advanced      │ No telemetry. All processing is local.          │  │
│ └───────────────┴─────────────────────────────────────────────────┘  │
│                                       [ Restore defaults ]  [ Close ]  │
└───────────────────────────────────────────────────────────────────────┘
```

**Categories:** Appearance (theme/density/font-scale/motion — §02), Editor/Grid, Validation (default profile, enabled rules), Fixes (bulk-confirm threshold), Keyboard (remap — [04-keyboard-shortcuts.md](04-keyboard-shortcuts.md)), Privacy (telemetry-off statement, network), Updates (opt-in update check), Advanced (logging level, autosave interval, paths).

**Key interactions:** changes apply live where possible (theme/density) or on Close; search jumps to a setting; Restore defaults per-category. **States:** normal · search-filtered · invalid value (inline validation, e.g. bad path).

## 13. Plugin manager

**Purpose:** Discover, enable/disable, inspect, and review permissions of plugins. See [../04-plugins/01-plugin-architecture.md](../04-plugins/01-plugin-architecture.md) and [../04-plugins/03-plugin-lifecycle-and-security.md](../04-plugins/03-plugin-lifecycle-and-security.md).

```
┌─ Plugins ─────────────────────────────────────────────────────────────┐
│ Installed (5)                         [ Open plugins folder ] [Refresh] │
├──────────────────────────┬────────────────────────────────────────────┤
│ ☑ Phone Normalizer 1.2.0 │ Phone Normalizer  v1.2.0  (api 2)           │
│ ☑ Address Rules   0.9.1  │ Adds E.164 phone validation + fixer.        │
│ ☐ Currency Pack   2.0.0  │ Author: ACME · License: MIT                 │
│ ⚠ Legacy XML      0.1.0  │ Provides: rules(2) fixers(1)                 │
│   (incompatible api)     │ Permissions: filesystem:none net:none ✓     │
│                          │ Status: loaded ✓                            │
│                          │ [ Disable ]  [ View details ]  [ Logs ]     │
└──────────────────────────┴────────────────────────────────────────────┘
```

**Key interactions:** toggle enable/disable (takes effect with isolation — a bad plugin can't crash the app); view manifest (id/version/api_version/entry points/permissions); see load status and per-plugin logs; permission badges (filesystem/network declarations — offline guarantee enforced by core).

**States:** none installed (empty + folder link) · loaded · disabled · incompatible (api_version mismatch, ⚠ + reason) · failed (isolated error, shows log link).

## 14. Command palette

**Purpose:** Keyboard-first access to every command and to navigation (go to issue/rule/session). Invoked with `Ctrl+Shift+P` (commands) and `Ctrl+P` (quick-open/go-to). See [04-keyboard-shortcuts.md](04-keyboard-shortcuts.md).

```
            ┌─ Command Palette ──────────────────────────────┐
            │ > fix all                                       │
            ├─────────────────────────────────────────────────┤
            │ ▸ Fix: Fix All Suggested              ⌘⇧F       │
            │ ▸ Fix: Trim whitespace (40)                    │
            │ ▸ Fix: Standardize dates → ISO (18)            │
            │ ▸ Validate: Re-run validation         F5       │
            │ ▸ View: Toggle Issue Explorer         F8       │
            │   …fuzzy-ranked; recent first when empty        │
            └─────────────────────────────────────────────────┘
```

**Key interactions:** type to fuzzy-filter command titles/categories; `Enter` runs the highlighted command; disabled commands shown grayed with reason; modes via prefix — `>` commands, `@` go-to issue, `:` go-to row, blank = recent + quick-open. Shows each command's current shortcut. The palette is the canonical mirror of the Command registry (see [01-ui-architecture.md](01-ui-architecture.md) §9).

**States:** open/empty (recent + suggestions) · filtering · no-match ("No matching commands").

## 15. Global states & conventions

Applied consistently across all screens (visual tokens in [02-design-system-and-theming.md](02-design-system-and-theming.md)):

| State | Convention |
|-------|------------|
| **Loading (determinate)** | progress bar/card with %, label, and `Cancel` for cancelable tasks |
| **Loading (indeterminate)** | spinner/indeterminate bar; respects reduced-motion |
| **Streaming** | partial results render incrementally with a running count + "still scanning…" hint |
| **Empty (good)** | friendly success message + next-step actions (e.g. Export) |
| **Empty (filtered)** | "No results match…" + Clear filters |
| **Empty (first-use)** | guidance + primary CTA |
| **Error (blocking)** | modal: title, plain message, expandable Details, suggested action |
| **Error (non-blocking)** | inline banner in the affected region + log entry; rest of UI usable |
| **Success transient** | toast (auto-dismiss) with optional action (Reveal/Open/Undo) |
| **Dirty / unsaved** | `*` marker + apply/discard prompts on close |
| **Disabled action** | grayed with tooltip explaining why (e.g. "No issues to fix") |

Conventions: every screen is fully keyboard-operable with a logical focus order and an `Esc`-to-dismiss for overlays/dialogs; destructive actions confirm; plain-language messages never expose stack traces (full detail to logs). Accessibility specifics are in [05-accessibility.md](05-accessibility.md).
