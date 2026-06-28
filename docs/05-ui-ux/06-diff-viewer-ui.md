# Diff Viewer UI

**Document:** 05-ui-ux/06-diff-viewer-ui.md
**Status:** Draft v1.0
**Last updated:** 2026-06-28
**Related:** [01-ui-architecture.md](01-ui-architecture.md), [02-design-system-and-theming.md](02-design-system-and-theming.md), [03-screens-and-layouts.md](03-screens-and-layouts.md), [04-keyboard-shortcuts.md](04-keyboard-shortcuts.md), [05-accessibility.md](05-accessibility.md), [../03-engine/08-diff-engine.md](../03-engine/08-diff-engine.md), [../03-engine/06-fix-engine.md](../03-engine/06-fix-engine.md), [../03-engine/07-undo-redo.md](../03-engine/07-undo-redo.md)

## Purpose

This document specifies the Diff Viewer UI: the screen that visualizes a structured `Changeset` (produced by the diff engine in [../03-engine/08-diff-engine.md](../03-engine/08-diff-engine.md)) as a side-by-side before/after grid, with synced scrolling, color-coded change highlighting, per-cell accept/revert, bulk preview, change navigation, large-changeset virtualization, and full keyboard control. The diff viewer is the trust surface of Import Doctor: every fix (single or bulk) is previewed here before commit, and committed changes can be reviewed and reverted here.

## Table of Contents

1. [Role & data contract](#1-role--data-contract)
2. [When the diff viewer appears](#2-when-the-diff-viewer-appears)
3. [Layouts: inline preview vs full viewer](#3-layouts-inline-preview-vs-full-viewer)
4. [Side-by-side grid anatomy](#4-side-by-side-grid-anatomy)
5. [Change highlighting & color legend](#5-change-highlighting--color-legend)
6. [Synced scrolling & alignment](#6-synced-scrolling--alignment)
7. [Per-cell accept / revert](#7-per-cell-accept--revert)
8. [Bulk preview & commit](#8-bulk-preview--commit)
9. [Navigating between changes](#9-navigating-between-changes)
10. [Large-changeset virtualization](#10-large-changeset-virtualization)
11. [Keyboard control](#11-keyboard-control)
12. [States](#12-states)
13. [Accessibility](#13-accessibility)
14. [Open questions / future](#14-open-questions--future)

---

## 1. Role & data contract

The diff viewer is a **pure consumer** of a `Changeset` value object from the application-layer diff engine. It contains no diff logic itself (no comparison, no fix computation); it renders the changeset and translates accept/revert gestures into `FixService` calls. This keeps the boundary clean per [01-ui-architecture.md](01-ui-architecture.md).

Consumed structure (from [../03-engine/08-diff-engine.md](../03-engine/08-diff-engine.md), summarized):

```python
@dataclass(frozen=True)
class CellChange:
    row: int
    col: int
    old_value: object | None
    new_value: object | None
    change_type: ChangeType          # MODIFIED | ADDED | REMOVED | (row add/remove)
    fix_label: str                   # e.g. "Standardize date"
    rule_id: str | None
    confidence: float | None         # for suggested fixes
    state: ChangeState               # STAGED | COMMITTED | REVERTED

@dataclass(frozen=True)
class Changeset:
    cell_changes: Sequence[CellChange]
    row_changes: Sequence[RowChange] # added/removed rows
    summary: ChangeSummary           # counts: cells, rows, columns affected
```

The viewer is backed by a `DiffPresenter` and two `DiffTableModel`s (left = before, right = after) sharing change metadata. Accept/revert emit `FixCommand`s through `FixService` so the action history and undo/redo stay authoritative (see [../03-engine/07-undo-redo.md](../03-engine/07-undo-redo.md)).

## 2. When the diff viewer appears

| Trigger | Mode | Source changeset |
|---------|------|------------------|
| Select an issue with a suggested fix | Inline preview (single change) | one-cell preview changeset |
| In-grid cell edit | Inline preview | one-cell changeset |
| `Fix this` (single fix) | Inline preview, confirm | one-cell changeset |
| Bulk fix from the bulk-action bar | Full viewer, preview before commit | multi-cell changeset (all matches) |
| Review committed changes (`Mod+D` on staged cell, or History entry) | Full viewer | committed changeset |
| Duplicate merge preview | Full viewer (record-level) | row/field changeset |

All fixes are **previewed before commit** (brief mandate): bulk and multi-cell operations always open the full viewer with an explicit Apply/Cancel; single suggested fixes show the inline preview with Accept/Skip.

## 3. Layouts: inline preview vs full viewer

**Inline preview** is a compact strip docked under the data grid in the workspace, for the currently selected single change:

```
── Diff preview (Row 3 · column date) ─────────────────────────────────
  Before:  13/13/2026        After:  2026-03-13   (Standardize date · 0.9)
                                            [ Accept ⌘↵ ]  [ Skip Esc ]
```

**Full viewer** is a dedicated side-by-side view (own tab/area or maximized dock) used for bulk previews and multi-change review. Toggle between side-by-side and inline (unified) layout with `Mod+\` (see [04-keyboard-shortcuts.md](04-keyboard-shortcuts.md)).

## 4. Side-by-side grid anatomy

```
┌─ Diff: Standardize dates → ISO · 18 changes · 18 rows · 1 column ──────────┐
│ [◀ Prev F⇧4][Next F4 ▶]  Sync:[on]  Layout:[Side-by-side ▾]  Hide unchanged:[ ]│
├──────────────────────────────────┬─────────────────────────────────────────┤
│            BEFORE                 │              AFTER                        │
│  # │ name     │ date              │  # │ name     │ date          │ ✓ / ⤺    │
│ ───┼──────────┼─────────────────  │ ───┼──────────┼───────────────┼───────── │
│  3 │ acme     │ 13/13/2026  ▌err  │  3 │ acme     │▐2026-03-13 ▌chg│ [✓][⤺]   │
│ 51 │ Beta Inc │ 03/04/26    ▌old  │ 51 │ Beta Inc │▐2026-03-04 ▌new│ [✓][⤺]   │
│ 77 │ Cyan LLC │ 5 Mar 2026  ▌old  │ 77 │ Cyan LLC │▐2026-03-05 ▌new│ [✓][⤺]   │
│ …  (virtualized; only change rows + context shown)                          │
├──────────────────────────────────┴─────────────────────────────────────────┤
│ Legend: ▌modified  ▌added  ▌removed  ▌staged  ▌committed   18 staged · 0 done │
│                                  [ Revert all ]   [ Cancel ]   [ Apply All ↵ ]│
└─────────────────────────────────────────────────────────────────────────────┘
```

Anatomy:

- **Two aligned grids** (`QTableView` × 2, `DiffTableModel` each): left shows original values, right shows post-fix values. Row gutters share line numbers/keys so corresponding rows align.
- **Header bar:** changeset title + summary counts, change navigation, sync toggle, layout toggle, "Hide unchanged rows" toggle.
- **Per-row action column** (right grid): accept (✓) and revert (⤺) for that change.
- **Change gutter:** a thin colored gutter glyph on each changed cell (▌) indicating change type, paired with color (non-color-only — see §5/§13).
- **Footer:** legend, staged/done tallies, and bulk actions.

When a row is added (in After only) or removed (in Before only), the missing side shows a muted placeholder row so alignment is preserved.

## 5. Change highlighting & color legend

Colors map to the design-system status/severity tokens (see [02-design-system-and-theming.md](02-design-system-and-theming.md) §4), each paired with a gutter glyph and accessible description so color is never the sole signal:

| Change type / state | Token | Gutter glyph | Meaning |
|---------------------|-------|--------------|---------|
| Modified (staged) | `status.staged` (violet) | ◐ | value changed, not yet committed |
| Modified (committed) | `status.success` (green) | ✓ | change applied/committed |
| Added (cell/row) | `status.success` tint + `+` | ＋ | new value/row |
| Removed (cell/row) | `severity.error` tint + `-` | － | value/row removed |
| Original side of a change | `bg.hover` neutral + strikethrough on removed | (left) | the "before" reference |
| Reverted | neutral (no highlight) | — | change undone, back to original |
| Source of an error fixed | `severity.error` marker on left | ✕ | the original was an error |

Within a modified cell, **intra-value diffing** is optional: for text values the changed substring can be emphasized (e.g. inserted chars underlined/bold, removed chars struck through) when the engine provides token-level deltas; otherwise the whole cell is highlighted. A "Hide unchanged rows" toggle collapses the grid to only changed rows (+ optional N context rows).

## 6. Synced scrolling & alignment

- **Synced scrolling** (default on): vertical and horizontal scroll of the two grids are bound bidirectionally via their scrollbars/`QScrollBar.valueChanged`, so before/after stay row- and column-aligned. Selection and current-row highlight mirror across panes.
- **Row alignment** is by changeset row mapping, not raw index, so inserted/removed rows keep counterparts aligned with placeholders.
- **Column alignment:** identical column order; columns with no changes can be optionally collapsed/dimmed to focus on changed columns.
- **Toggle** sync off (`Mod+Y` in diff context) to scroll panes independently (e.g. to compare distant rows).
- Re-sync snaps both panes to the current change.

## 7. Per-cell accept / revert

Each change can be individually accepted or reverted (granular control, brief's "explicit Apply vs Discard" applied per change):

- **Accept (✓ / `Mod+Enter`):** commits the staged change for that cell — `FixService.commit(change)` applies the `FixCommand` to the staging layer's committed state; the cell flips from violet (staged) to green (committed); it remains visible and revertible.
- **Revert (⤺ / `Mod+Backspace`):** discards the change for that cell; the After value returns to the original; the row's highlight clears. If already committed, revert pushes an inverse `FixCommand` (undoable).
- Accept/revert never mutate the original source file; they operate on the in-memory staging layer (see [../03-engine/06-fix-engine.md](../03-engine/06-fix-engine.md)).
- A per-cell **confidence indicator** (small bar/percentage) appears for suggested fixes so users can prioritize trust (low-confidence fixes flagged for manual review).
- Inline-preview mode offers the same Accept/Skip for the single selected change.

## 8. Bulk preview & commit

For a bulk fix (one rule applied across all matching issues):

1. Choosing the bulk fix builds a **preview changeset** (no commit yet) on a worker and opens the full viewer.
2. The header summarizes impact: "About to change N values across M rows in K columns" (affected-count confirmation per brief).
3. The user can deselect/revert individual changes before committing (per-cell control), then:
   - **Apply All (`Mod+Shift+Enter` / footer):** commits the remaining staged changes as **one undoable transaction** (bulk = single history entry — see [../03-engine/07-undo-redo.md](../03-engine/07-undo-redo.md)).
   - **Revert All / Cancel:** discards the preview without touching committed state.
4. On commit, Health updates and the issue list refreshes; a toast confirms with an Undo affordance.
5. Large bulk commits run on the `TaskManager` with progress + cancellation.

## 9. Navigating between changes

- **Next/Prev change:** `F4` / `Shift+F4` (also `Mod+Down`/`Mod+Up`) move the current-change cursor to the next/previous change, scrolling both panes and selecting the cell in both.
- **First/Last change:** `Mod+Home` / `Mod+End`.
- A **change minimap / scroll markers** on the right edge shows the distribution of changes across the dataset (colored ticks by change type), clickable to jump.
- The header shows "change X of N".
- Navigation wraps optionally (configurable) and announces position changes to screen readers (§13).
- From the data grid, `Mod+D` on a staged cell opens the diff focused on that change; selecting an issue in the Issue Explorer focuses its corresponding change.

## 10. Large-changeset virtualization

The diff viewer must handle changesets over very large datasets (millions of rows) without freezing:

- **Viewport virtualization:** both `QTableView`s render only visible rows via the lazy `DiffTableModel`s, pulling values on demand from the staging `Dataset` (see [../02-architecture/06-large-file-streaming.md](../02-architecture/06-large-file-streaming.md)). No full materialization.
- **Change index:** the changeset exposes an ordered index of changed locations, so "Hide unchanged" and change-navigation operate on a compact list independent of dataset size; the minimap is built from this index.
- **Sparse rendering:** with "Hide unchanged rows" on (default for very large changesets), only changed rows (+ context) are modeled, keeping the view small regardless of dataset size.
- **Background changeset build:** computing a bulk preview changeset runs on a worker with progress; the viewer opens with a streaming/partial changeset and fills as batches arrive (consistent with the streaming model in [01-ui-architecture.md](01-ui-architecture.md) §8).
- **Cancellation:** building/committing large changesets is cancelable.
- **Threshold UX:** beyond a configurable change-count threshold, the viewer defaults to summary + hide-unchanged and warns that per-cell review of every change is impractical, steering users to bulk Apply/Revert with spot-checks.

## 11. Keyboard control

Full diff control without a pointer (canonical map in [04-keyboard-shortcuts.md](04-keyboard-shortcuts.md) §10):

| Action | Key |
|--------|-----|
| Next / previous change | `F4` / `Shift+F4` (`Mod+Down`/`Mod+Up`) |
| First / last change | `Mod+Home` / `Mod+End` |
| Accept current change | `Mod+Enter` |
| Revert current change | `Mod+Backspace` |
| Accept all / Revert all | `Mod+Shift+Enter` / `Mod+Shift+Backspace` |
| Toggle synced scrolling | `Mod+Y` (diff context) |
| Toggle layout (side-by-side ↔ inline) | `Mod+\` |
| Toggle hide-unchanged | `Mod+Shift+U` |
| Close diff / cancel preview | `Esc` |

Arrow keys move the cell cursor (mirrored across panes when sync on); `Tab` moves between the grids and the action controls.

## 12. States

- **Empty / no changes:** "No changes to preview" (e.g. an idempotent fix produced nothing) with a `Close` action; the inline preview hides itself.
- **Building (preview):** progress indicator while the changeset is computed on a worker; partial rows stream in; `Cancel` available.
- **Ready (staged):** changes shown, per-cell and bulk actions enabled.
- **Committing:** progress for large commits; controls disabled except `Cancel`.
- **Committed / reviewing:** committed changes shown green; revert still available.
- **Error:** if the diff/fix worker fails, a non-blocking banner shows a plain-language message + `Details`/`Retry`; staging is left unchanged (atomic — partial application is rolled back).
- **Stale:** if the underlying data changed since the preview was built, the viewer flags "Preview out of date — Rebuild".

## 13. Accessibility

Per [05-accessibility.md](05-accessibility.md):

- **Non-color cues:** every change uses a gutter glyph + accessible description in addition to color; color-vision-safe tokens; optional pattern fill applies to diff cells too.
- **Accessible cell description:** each changed cell exposes "row {r}, column {c}: changed from '{old}' to '{new}', {fix_label}, {state}, confidence {c}" so screen readers convey the full diff without sight.
- **Change navigation announcements:** moving to a change announces "change X of N, row r column c, before … after …" politely.
- **Keyboard-complete:** all accept/revert/navigation operable by keyboard with visible focus; the two grids and action controls are in a logical tab order; `Esc` closes.
- **Reduced motion:** scroll-sync and jump-to-change snap without animation when reduced motion is on.
- **Contrast:** diff highlight backgrounds keep underlying text at ≥ 4.5:1; gutter glyphs and minimap ticks ≥ 3:1.

## 14. Open questions / future

- **Three-way diff** (original vs schema-expected vs current) for schema-driven fixes — deferred.
- **Word/character-level intra-cell diff** rendering quality — depends on diff-engine token deltas; ship cell-level first.
- **Export the diff** as a standalone change-log/report (overlaps with export change-log in [../03-engine/10-export-engine.md](../03-engine/10-export-engine.md)).
- **Record-level merge diff** for duplicate resolution — shares this viewer's components; detailed UX in [03-screens-and-layouts.md](03-screens-and-layouts.md) §10.
- **Side-by-side comparison of two sessions/files** (not just before/after) — future, depends on multi-session compare in [01-ui-architecture.md](01-ui-architecture.md) §15.
