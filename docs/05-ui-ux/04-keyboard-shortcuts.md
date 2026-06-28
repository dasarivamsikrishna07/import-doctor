# Keyboard Shortcuts

**Document:** 05-ui-ux/04-keyboard-shortcuts.md
**Status:** Draft v1.0
**Last updated:** 2026-06-28
**Related:** [01-ui-architecture.md](01-ui-architecture.md), [03-screens-and-layouts.md](03-screens-and-layouts.md), [05-accessibility.md](05-accessibility.md), [06-diff-viewer-ui.md](06-diff-viewer-ui.md), [../02-architecture/10-configuration.md](../02-architecture/10-configuration.md)

## Purpose

This document defines Import Doctor's complete keyboard model: the default shortcut map (by context), the command palette catalog, the remapping/persistence mechanism, conflict handling, and cross-platform key differences (Ctrl vs Cmd). Import Doctor is keyboard-first — every command is reachable without a mouse. Shortcuts bind to **command ids** (see [01-ui-architecture.md](01-ui-architecture.md) §9), so menus, toolbar, palette, and shortcuts stay in sync.

## Table of Contents

1. [Conventions & notation](#1-conventions--notation)
2. [Cross-platform key mapping](#2-cross-platform-key-mapping)
3. [Contexts & resolution order](#3-contexts--resolution-order)
4. [Global shortcuts](#4-global-shortcuts)
5. [File shortcuts](#5-file-shortcuts)
6. [Edit / undo shortcuts](#6-edit--undo-shortcuts)
7. [Navigation shortcuts](#7-navigation-shortcuts)
8. [Issue list shortcuts](#8-issue-list-shortcuts)
9. [Data grid shortcuts](#9-data-grid-shortcuts)
10. [Diff viewer shortcuts](#10-diff-viewer-shortcuts)
11. [Export shortcuts](#11-export-shortcuts)
12. [Command palette](#12-command-palette)
13. [Remapping, persistence & profiles](#13-remapping-persistence--profiles)
14. [Conflict handling](#14-conflict-handling)
15. [Open questions / future](#15-open-questions--future)

---

## 1. Conventions & notation

- Notation uses the platform-neutral name **`Mod`** for the primary modifier: **Ctrl** on Windows/Linux, **Cmd (⌘)** on macOS. `Alt` = Option (⌥) on macOS. `Shift` (⇧) is the same everywhere.
- Chord shortcuts (two-step) are written `Mod+K, Mod+T` (press the first combo, release, press the second).
- All shortcuts are implemented with `QKeySequence` / `QAction` / `QShortcut`; Qt's `QKeySequence::StandardKey` is used where a platform-standard exists (Open, Save, Undo, etc.) so each OS gets its native binding automatically.
- Bindings resolve to **command ids**; the same command is invokable from the palette and menus.

## 2. Cross-platform key mapping

| Concept | Windows / Linux | macOS |
|---------|------------------|-------|
| Primary modifier `Mod` | `Ctrl` | `Cmd ⌘` |
| Secondary modifier | `Alt` | `Option ⌥` |
| Preferences | `Ctrl+,` | `Cmd+,` (native) |
| Quit | `Ctrl+Q` | `Cmd+Q` (native) |
| Help / shortcuts cheatsheet | `F1` | `Cmd+/` or `F1` |
| Context menu | `Menu` key / `Shift+F10` | `Ctrl+click` / `Shift+F10` |
| Word-jump in fields | `Ctrl+←/→` | `Option+←/→` |
| Line start/end in fields | `Home`/`End` | `Cmd+←/→` |

Qt resolves `StandardKey` per platform automatically; custom shortcuts using `Mod` are defined once and rendered with the platform glyphs in menus and the palette. macOS uses native menu roles for Preferences, About, Quit, Hide, and the application menu.

## 3. Contexts & resolution order

Shortcuts are scoped so the same key can mean different things where unambiguous. Resolution is innermost-focus-wins:

```
Focused widget context (e.g. Diff viewer, Issue list, Data grid, Dialog)
        ▼ (if unhandled)
Active session / workspace context
        ▼
Window / global context
        ▼
Application standard keys (OS native)
```

Overlays (command palette, modal dialogs) capture input while open and restore focus on close. `Esc` always dismisses the topmost overlay/popup first.

## 4. Global shortcuts

| Command id | Action | Default |
|------------|--------|---------|
| `palette.commands` | Open command palette | `Mod+Shift+P` |
| `palette.goto` | Quick open / go-to (issue/row/session) | `Mod+P` |
| `app.preferences` | Open Preferences | `Mod+,` |
| `app.quit` | Quit | `Mod+Q` |
| `help.shortcuts` | Show keyboard cheatsheet | `F1` |
| `view.toggleIssueExplorer` | Toggle Issue Explorer dock | `F8` |
| `view.toggleHealth` | Toggle Health panel | `Mod+Shift+H` |
| `view.toggleHistory` | Toggle Action History | `Mod+Shift+Y` |
| `view.toggleSchema` | Toggle Schema panel | `Mod+Shift+S` |
| `view.focusGrid` | Focus data grid | `Mod+1` |
| `view.focusIssues` | Focus Issue Explorer | `Mod+2` |
| `view.focusDiff` | Focus Diff preview | `Mod+3` |
| `view.toggleTheme` | Cycle theme (light/dark/system) | `Mod+Shift+T` |
| `tools.plugins` | Open Plugin manager | `Mod+Shift+G` |
| `window.zoomIn` / `zoomOut` / `zoomReset` | Font scale | `Mod+=` / `Mod+-` / `Mod+0` |

## 5. File shortcuts

| Command id | Action | Default |
|------------|--------|---------|
| `file.open` | Open file (import) | `Mod+O` |
| `file.openRecent` | Recent files submenu | `Mod+Shift+O` |
| `file.saveSession` | Save session | `Mod+S` |
| `file.saveSessionAs` | Save session as… | `Mod+Shift+S` *(if not used by Schema)* |
| `file.closeSession` | Close current session tab | `Mod+W` |
| `file.newSession` | New (open another file) | `Mod+N` |
| `file.export` | Open Export dialog | `Mod+E` |
| `file.reimport` | Re-import with new parse options | `Mod+Shift+R` |

> Note: `Mod+Shift+S` is allocated to "Save session as…"; the Schema panel toggle uses it only when no session-save conflict — see [§14](#14-conflict-handling). The shipped defaults resolve this by assigning Schema toggle to `Mod+Shift+S` only on platforms where Save-As maps to a `StandardKey` distinct combo; the canonical default for Schema toggle is documented above and validated by the conflict test.

## 6. Edit / undo shortcuts

| Command id | Action | Default |
|------------|--------|---------|
| `edit.undo` | Undo last command | `Mod+Z` |
| `edit.redo` | Redo | `Mod+Y` *(Win/Linux)* / `Mod+Shift+Z` *(macOS)* |
| `edit.find` | Find / search issues | `Mod+F` |
| `edit.findNext` | Next match / next issue | `F3` / `Mod+G` |
| `edit.findPrev` | Previous match | `Shift+F3` / `Mod+Shift+G` |
| `edit.copy` | Copy selection (cells/issue) | `Mod+C` |
| `edit.cut` | Cut cell value (creates fix) | `Mod+X` |
| `edit.paste` | Paste into cell (creates fix) | `Mod+V` |
| `edit.editCell` | Begin editing focused cell | `F2` / `Enter` |
| `edit.cancelEdit` | Cancel in-cell edit | `Esc` |

Undo/redo are command-pattern backed; bulk operations undo as a single transaction (see [../03-engine/07-undo-redo.md](../03-engine/07-undo-redo.md)).

## 7. Navigation shortcuts

| Command id | Action | Default |
|------------|--------|---------|
| `nav.nextSession` | Next session tab | `Mod+Tab` / `Ctrl+PgDn` |
| `nav.prevSession` | Previous session tab | `Mod+Shift+Tab` / `Ctrl+PgUp` |
| `nav.gotoSession.N` | Jump to tab N | `Mod+Alt+1..9` |
| `nav.back` | Back (navigation history) | `Alt+Left` |
| `nav.forward` | Forward | `Alt+Right` |
| `nav.nextIssue` | Go to next issue (and select cell) | `F4` / `Mod+.` |
| `nav.prevIssue` | Go to previous issue | `Shift+F4` / `Mod+,`* |
| `nav.firstIssue` / `nav.lastIssue` | First / last issue | `Mod+Home` / `Mod+End` |
| `nav.gotoRow` | Go to row… | `Mod+L` |
| `nav.gotoCell` | Go to cell (row,col) | `Mod+Shift+L` |
| `nav.nextDimension` | Cycle Health dimension focus | `]` / `[` (in Health panel) |

\* `Mod+,` is Preferences globally; `nav.prevIssue` `Mod+,` applies only within the issue/grid context where Preferences is reachable via palette — conflict noted in [§14](#14-conflict-handling). Canonical default for `nav.prevIssue` is `Shift+F4`.

## 8. Issue list shortcuts

Context: Issue Explorer focused.

| Command id | Action | Default |
|------------|--------|---------|
| `issues.fixSelected` | Fix selected issue(s) | `Enter` / `Mod+Enter` |
| `issues.fixAllOfRule` | Fix all issues of this rule | `Mod+Shift+Enter` |
| `issues.ignore` | Ignore selected issue(s) | `Del` |
| `issues.unignore` | Restore ignored | `Mod+Del` |
| `issues.goToCell` | Reveal in data grid | `Space` |
| `issues.explain` | Explain ("Why flagged?") | `Mod+I` |
| `issues.expand` / `issues.collapse` | Expand/collapse group | `→` / `←` |
| `issues.expandAll` / `collapseAll` | Expand/collapse all groups | `Mod+→` / `Mod+←` |
| `issues.cycleGroupBy` | Cycle group-by (rule/column/severity/none) | `Mod+Shift+B` |
| `issues.selectAll` | Select all visible issues | `Mod+A` |
| `issues.toggleFilterSeverity.*` | Toggle severity filter chips | `Alt+1` (Error) `Alt+2` (Warn) `Alt+3` (Info) |
| `issues.clearFilters` | Clear all filters | `Mod+Shift+Backspace` |
| `issues.focusSearch` | Focus issue search box | `Mod+F` (when explorer focused) |

Arrow keys navigate the list/tree; `Home`/`End` jump to first/last; type-ahead matches the first column.

## 9. Data grid shortcuts

Context: Data grid focused.

| Command id | Action | Default |
|------------|--------|---------|
| `grid.move*` | Cell navigation | Arrow keys |
| `grid.pageUp` / `pageDown` | Page scroll | `PgUp` / `PgDn` |
| `grid.rowStart` / `rowEnd` | First/last column in row | `Home` / `End` |
| `grid.top` / `bottom` | First/last row | `Mod+Home` / `Mod+End` |
| `grid.edit` | Edit cell | `F2` / `Enter` |
| `grid.commitEdit` | Commit edit (creates FixCommand) | `Enter` |
| `grid.selectColumn` | Select whole column | `Mod+Space` |
| `grid.selectRow` | Select whole row | `Shift+Space` |
| `grid.extendSelection` | Range select | `Shift+arrows` |
| `grid.copy` | Copy cells | `Mod+C` |
| `grid.jumpNextIssueCell` | Next flagged cell | `F4` |
| `grid.openDiffForCell` | Open diff for staged cell | `Mod+D` |

## 10. Diff viewer shortcuts

Context: Diff viewer focused (see [06-diff-viewer-ui.md](06-diff-viewer-ui.md)).

| Command id | Action | Default |
|------------|--------|---------|
| `diff.nextChange` | Jump to next change | `F4` / `Mod+Down` |
| `diff.prevChange` | Jump to previous change | `Shift+F4` / `Mod+Up` |
| `diff.acceptChange` | Accept (commit) current change | `Mod+Enter` |
| `diff.revertChange` | Revert current change | `Mod+Backspace` |
| `diff.acceptAll` | Accept all in changeset | `Mod+Shift+Enter` |
| `diff.revertAll` | Revert all | `Mod+Shift+Backspace` |
| `diff.toggleSync` | Toggle synced scrolling | `Mod+Shift+Y`* |
| `diff.toggleLayout` | Side-by-side ↔ inline | `Mod+\` |
| `diff.close` | Close diff | `Esc` |

\* When the History toggle (`Mod+Shift+Y`) is global, the diff sync toggle resolves only in diff context. The default for sync toggle in the shipped map is `Mod+Y` within diff context (Y for "sYnc"); see [§14](#14-conflict-handling).

## 11. Export shortcuts

Context: anywhere (opens dialog) and within Export dialog.

| Command id | Action | Default |
|------------|--------|---------|
| `file.export` | Open Export dialog | `Mod+E` |
| `export.confirm` | Confirm export | `Enter` |
| `export.cancel` | Cancel | `Esc` |
| `export.changeFormat` | Focus format selector | `Mod+Shift+F` |
| `export.saveProfile` | Save current options as profile | `Mod+Shift+P`* (within dialog) |
| `export.toggleChangeLog` | Toggle change-log export | `Mod+L` (within dialog) |

\* In-dialog `Mod+Shift+P` is contextual; the global palette is suppressed while the modal export dialog is open.

## 12. Command palette

The command palette (`Mod+Shift+P`) is the universal command surface and the canonical catalog of all commands. Quick-open/go-to is `Mod+P`.

**Modes (by leading character):**

| Prefix | Mode | Example |
|--------|------|---------|
| `>` (default for `Mod+Shift+P`) | Run a command | `> fix all` |
| (blank, `Mod+P`) | Quick open recent / go-to | `q2_sales` |
| `@` | Go to issue (by rule/message) | `@ invalid date` |
| `:` | Go to row number | `:1024` |
| `#` | Go to column | `#amount` |
| `?` | Help — list palette modes | `?` |

**Behavior**

- Fuzzy ranking over command **title** + **category**; recently used commands rank first when the query is empty.
- Each result shows its category, current shortcut (rendered with platform glyphs), and disabled state with reason.
- `Enter` executes; `Tab`/arrows move selection; `Esc` closes and restores focus.
- The palette is generated from the live Command registry, so newly registered (including plugin-contributed) commands appear automatically.

**Catalog (representative — full set = all command ids in this doc):** File (open, export, save session, close), Validate (re-run, run rule), Fix (fix all, trim whitespace, standardize dates, fill missing, remove duplicates), View (toggle docks, focus regions, theme), Schema (infer, import, validate), Duplicates (review, auto-resolve), Navigation (next/prev issue, go to row/cell), Plugins (open manager, enable/disable), Help (shortcuts, about).

## 13. Remapping, persistence & profiles

- **Remappable:** Preferences ▸ Keyboard provides a searchable list of all commands with their current binding. Users record a new chord by focusing a binding and pressing keys; "Reset" restores the default; "Reset all" restores the whole map.
- **Persistence:** the keymap is stored via the `ConfigStore` (QSettings) as command-id → key-sequence overrides under `ui/keymap/*` (only deltas from defaults are stored, so default changes in upgrades propagate). See [../02-architecture/10-configuration.md](../02-architecture/10-configuration.md).
- **Import/export keymap:** users can export their keymap to JSON and import it (team sharing, backup).
- **Keymap presets:** optional presets — "Default", "VS Code-style", "Excel-style" — selectable in Preferences; a preset is a named override set applied atop defaults.
- **Live application:** rebinding takes effect immediately (rebinds the `QAction`/`QShortcut`), no restart.

```python
class ShortcutManager(QObject):
    bindingChanged = Signal(str, str)        # command_id, key_sequence
    def binding(self, command_id: str) -> QKeySequence: ...
    def rebind(self, command_id: str, seq: QKeySequence) -> RebindResult: ...
    def reset(self, command_id: str) -> None: ...
    def reset_all(self) -> None: ...
    def export_map(self, path: Path) -> None: ...
    def import_map(self, path: Path) -> None: ...
    def conflicts(self, seq: QKeySequence, context: str) -> list[str]: ...
```

## 14. Conflict handling

- **Detection:** when a user assigns a sequence, `ShortcutManager.conflicts()` checks for collisions **within the same context** (and global). Same sequence in *different* non-overlapping contexts is allowed (and expected — e.g. `Enter` means "edit cell" in the grid and "fix issue" in the issue list).
- **Resolution UI:** on a same-context collision, a non-blocking prompt offers: "Reassign (unbind the other command)" or "Cancel". The previously bound command becomes unbound and is flagged in the list until reassigned.
- **Reserved/native keys:** OS-reserved and Qt `StandardKey` sequences (Quit, Preferences on macOS, window management) cannot be overridden; attempting to bind them warns and is rejected.
- **Default-map guarantee:** an automated test asserts the shipped default map has **no same-context conflicts** across all tables in this document, resolving the starred notes above by these canonical defaults:
  - `nav.prevIssue` = `Shift+F4` (the `Mod+,` alternative is dropped from defaults to avoid the Preferences clash).
  - `view.toggleSchema` = `Mod+Shift+S`; `file.saveSessionAs` is reached via menu/palette and bound to `Mod+Alt+S` to avoid the clash.
  - `diff.toggleSync` = `Mod+Y` (diff context only); `view.toggleHistory` = `Mod+Shift+Y` (global).
- **Discoverability:** unresolved/unbound commands are still runnable via the palette, so a missing shortcut never blocks an action.

## 15. Open questions / future

- **Vim-style modal navigation** for power users in the grid — deferred (could ship as a keymap preset).
- **Multi-key leader sequences** (`Mod+K` chords for namespaced commands) beyond the few defined — expand if the command set grows.
- **Per-context cheatsheet overlay** (context-sensitive `F1`) showing only the focused context's bindings.
- **Plugin-contributed shortcuts** — plugins register commands; default bindings they request are subject to conflict checks and can be overridden by the user.
