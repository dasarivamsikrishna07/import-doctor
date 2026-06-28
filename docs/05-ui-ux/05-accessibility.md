# Accessibility

**Document:** 05-ui-ux/05-accessibility.md
**Status:** Draft v1.0
**Last updated:** 2026-06-28
**Related:** [01-ui-architecture.md](01-ui-architecture.md), [02-design-system-and-theming.md](02-design-system-and-theming.md), [03-screens-and-layouts.md](03-screens-and-layouts.md), [04-keyboard-shortcuts.md](04-keyboard-shortcuts.md), [06-diff-viewer-ui.md](06-diff-viewer-ui.md), [../07-quality/01-testing-strategy.md](../07-quality/01-testing-strategy.md)

## Purpose

This document specifies Import Doctor's accessibility requirements and implementation approach: full keyboard operability and focus management, accessible names/roles via the Qt accessibility framework, screen-reader support, high-contrast theming, scalable UI / font scaling, WCAG color-contrast targets, reduced motion, and the testing approach. The target is **WCAG 2.2 Level AA** conformance for the desktop UI, with AAA-leaning options where feasible (high-contrast themes, large font scaling).

## Table of Contents

1. [Standards & goals](#1-standards--goals)
2. [Keyboard operability & focus management](#2-keyboard-operability--focus-management)
3. [Accessible names, roles & descriptions (Qt accessibility)](#3-accessible-names-roles--descriptions-qt-accessibility)
4. [Screen-reader support](#4-screen-reader-support)
5. [Color, contrast & non-color cues](#5-color-contrast--non-color-cues)
6. [High-contrast themes](#6-high-contrast-themes)
7. [Scalable UI & font scaling](#7-scalable-ui--font-scaling)
8. [Reduced motion](#8-reduced-motion)
9. [Live regions & dynamic content](#9-live-regions--dynamic-content)
10. [Component accessibility checklist](#10-component-accessibility-checklist)
11. [Testing approach](#11-testing-approach)
12. [Open questions / future](#12-open-questions--future)

---

## 1. Standards & goals

| Goal | Target |
|------|--------|
| Conformance | WCAG 2.2 Level AA (POUR: Perceivable, Operable, Understandable, Robust) |
| Keyboard | 100% of functionality operable without a pointer (WCAG 2.1.1) |
| Contrast | Normal text ≥ 4.5:1; large text/UI components/graphical objects ≥ 3:1 (WCAG 1.4.3, 1.4.11) |
| Text scaling | Usable at up to 200% (WCAG 1.4.4) via font-scale to 2.0× |
| Screen readers | Windows Narrator + NVDA, macOS VoiceOver, Linux Orca |
| Motion | Honor reduced-motion preference (WCAG 2.3.3) |
| Focus visibility | Always-visible focus indicator (WCAG 2.4.7, 2.4.11) |

Accessibility is treated as a baseline requirement, not a feature: it is part of the definition of done for every screen and is regression-tested in CI.

## 2. Keyboard operability & focus management

- **Everything is reachable by keyboard** — see the full map in [04-keyboard-shortcuts.md](04-keyboard-shortcuts.md). No action is mouse-only.
- **Logical focus order:** `Tab`/`Shift+Tab` traverse controls in reading order. Tab order is set explicitly with `QWidget.setTabOrder()` for composite widgets so it never relies on construction order. Within a screen the order is: primary action region → supporting panels → status.
- **Focus containment in overlays:** modal dialogs and the command palette trap focus (focus cannot tab out while open) and restore focus to the previously focused widget on close (WCAG 2.4.3).
- **Visible focus indicator:** a 2 px `border.focus` ring (token `border.width.focus`) on every focusable control, with contrast ≥ 3:1 against adjacent colors. Focus is never removed by a `:focus { outline: none }` without a replacement indicator.
- **Item-view navigation:** data grid, issue list/tree, and history use arrow keys, `Home`/`End`, `PgUp`/`PgDn`, type-ahead, and `Space`/`Enter` activation; group rows expand/collapse with `←`/`→`.
- **No keyboard traps** (WCAG 2.1.2): any component entered by keyboard can be exited by keyboard (`Esc`, `Tab`).
- **Skip/jump:** `Mod+1/2/3` jump focus directly to grid / issues / diff regions, providing a "skip to content" equivalent.
- **Access keys / mnemonics:** menus and dialog buttons use `&`-mnemonics (e.g. `&Export`) shown as underlines when `Alt` is held (platform-appropriate).

## 3. Accessible names, roles & descriptions (Qt accessibility)

Import Doctor uses Qt's accessibility bridge (which maps to MSAA/UIA on Windows, NSAccessibility on macOS, AT-SPI on Linux). Every meaningful widget exposes:

| Property | API | Example |
|----------|-----|---------|
| Accessible name | `setAccessibleName()` | severity icon → "Error" |
| Accessible description | `setAccessibleDescription()` | "Invalid date format in row 3, column date" |
| Role | `QAccessible::Role` (usually inferred from widget; overridden via `QAccessibleInterface` when custom) | gauge → `ProgressBar`/`Indicator` |
| State | reflected automatically (focused, selected, checked, disabled) | filter chip checked/unchecked |
| Value | for sliders/gauges/progress | health gauge value 0–100 |

Rules:

- **Icon-only controls always have an accessible name** (e.g. toolbar buttons, severity badges, chip remove "✕" → "Remove filter: Error"). Decorative-only graphics are marked as such so screen readers ignore them.
- **Custom-painted widgets** (health gauge, sparkline, diff gutter) implement a `QAccessibleInterface` exposing role + value + textual description (e.g. gauge: "Health score 78 out of 100").
- **Tables** expose row/column headers and cell coordinates so screen readers announce "row 3, column date, value 13/13/2026, error". Issue list rows expose a composed name: "{severity}: {rule} at row {r} column {c} — {message}".
- **Labels are programmatically associated** with their inputs via `QLabel.setBuddy()` so the label is announced when the field is focused.
- **Grouping:** related controls (e.g. parse-options groups) use `QGroupBox` with accessible names so AT can announce the section.

## 4. Screen-reader support

- **Supported readers:** NVDA + Narrator (Windows), VoiceOver (macOS), Orca (Linux). Behavior verified against each during release testing.
- **Announcements on key events:** issue selection, fix applied/reverted, validation start/finish, export success/failure, and theme change are announced via accessibility notifications / live regions (§9).
- **Plain language:** all accessible names/descriptions and announcements use the same plain, jargon-free language as visible UI (the brief mandates plain-language messages); no raw rule internals or stack traces are read out.
- **No reliance on visual-only cues:** anything conveyed by color/position is also available as text the reader can access (e.g. staged vs committed state is in the cell's accessible description, not only its color).
- **Progress feedback:** background tasks expose progress via accessible `ProgressBar` value and periodic (rate-limited) live announcements ("Validating, 60 percent").

## 5. Color, contrast & non-color cues

- **Contrast targets** (validated in CI by a token-contrast test over every theme — see [02-design-system-and-theming.md](02-design-system-and-theming.md) §3–4):
  - Body text vs background ≥ 4.5:1.
  - Large text (≥ 18 px bold / 24 px) ≥ 3:1.
  - UI component boundaries, focus ring, and meaningful graphics (icons, gauge segments, chart bars) ≥ 3:1.
- **Color is never the only signal** (WCAG 1.4.1): severity uses distinct **icon shapes + text labels** in addition to color (✕ error / △ warning / ⓘ info / ✓ fixed / ◐ staged / ⊘ ignored). Diff highlights pair color with a gutter glyph and an accessible cell description.
- **Colorblind-safe palette:** the severity triad (red / amber / blue) avoids the red-green confusion axis; staged uses violet, distinct from success green. Validated against simulated protanopia/deuteranopia/tritanopia.
- **Optional pattern fill:** an accessibility setting (`ui/theme/patternFill`) adds diagonal hatching to severity cell backgrounds so status is distinguishable without any color perception.

## 6. High-contrast themes

- Built-in `hc-light` and `hc-dark` themes (see [02-design-system-and-theming.md](02-design-system-and-theming.md) §12) provide maximum-contrast text pairs, 2 px solid borders on all controls, removal of subtle tints, and disabled drop shadows (structure conveyed by borders).
- **System high-contrast follow:** when the OS reports a high-contrast scheme (e.g. Windows Contrast Themes), `system` theme resolves to the appropriate `hc-*` variant automatically, and on Windows the app honors the OS high-contrast palette where the platform forces it.
- Focus indicators in HC themes are thicker (3 px) and use a maximally contrasting color.

## 7. Scalable UI & font scaling

- **Font scale** 0.85×–2.0× (default 1.0×) multiplies all typography tokens and proportionally scales control/row heights; layouts use Qt layout managers (`QVBoxLayout`, `QHBoxLayout`, `QSplitter`) and size policies so they reflow without clipping or overlap up to 200% (WCAG 1.4.4). `Mod+=` / `Mod+-` / `Mod+0` adjust it live.
- **Density** (Comfortable/Compact/Spacious) composes with font scale.
- **High-DPI:** Qt high-DPI scaling enabled; SVG icons render crisply at any `devicePixelRatio` (see [02-design-system-and-theming.md](02-design-system-and-theming.md) §8). The app respects per-monitor DPI on Windows and Retina on macOS.
- **No fixed pixel text containers** that would truncate at large scales; text elides with a tooltip showing the full value rather than being clipped silently.
- **Reflow:** content remains usable without horizontal scrolling for text at 200% where layout permits; tabular data legitimately scrolls (data tables are exempt from reflow under WCAG 1.4.10).

## 8. Reduced motion

- Honors the OS "reduce motion" preference and an in-app override (`ui/theme/reducedMotion`). When enabled, all non-essential animations collapse to instant (`motion.instant`); panel/palette transitions and hover animations are disabled.
- Only essential progress feedback remains; indeterminate spinners switch to a static/low-motion presentation where possible (e.g. a text "Working…" with a static indicator).
- No content flashes more than three times per second (WCAG 2.3.1); progress and gauge animations are smooth and below the flash threshold.

## 9. Live regions & dynamic content

Streaming validation, fixes, and background tasks update the UI continuously; accessibility handles this without overwhelming the user:

- **Polite announcements** for incremental updates: the issue-count status ("3,420 issues found") and Health changes are announced politely (do not interrupt), rate-limited to avoid chatter during fast streaming.
- **Assertive announcements** for outcomes the user is waiting on: "Validation complete, 12 errors", "Fix applied to 40 rows", "Export failed — unsupported destination".
- **Status bar** acts as a live region for progress; its accessible value updates as tasks progress, and a `Cancel` action is always keyboard-reachable.
- Newly inserted issue rows (from `issuesBatch`) do not steal focus; focus stays where the user placed it.

## 10. Component accessibility checklist

| Component | Name/role | Keyboard | Notes |
|-----------|-----------|----------|-------|
| Data grid | table role; row/col headers; cell coords | full arrow/edit nav | staged/issue state in cell description |
| Issue list/tree | tree/list with group headers | arrows, expand/collapse, activate | composed accessible name per issue |
| Severity badge | name = severity text | n/a (decorative within row) | shape + label, not color-only |
| Filter chip | name = "Filter: X (active)" | focusable, `Space` toggle, `Del` remove | remove button has its own name |
| Health gauge | indicator role, value 0–100 | focusable; dimensions navigable | "78 out of 100" + per-dimension values |
| Bulk-action menu | menu role | full menu keyboard nav | each item announces affected count |
| Diff viewer | two tables, change role | next/prev/accept/revert keys | per-cell before→after in description (see [06-diff-viewer-ui.md](06-diff-viewer-ui.md)) |
| Action History | list, current-state marker | arrows + activate to jump | each entry labels action + count |
| Command palette | listbox + searchbox roles | full keyboard; focus trap | shows + announces shortcuts |
| Dialogs | dialog role; titled | focus trap + restore; `Esc` close | label/buddy associations |
| Toasts | status/alert role | dismissible by keyboard | not focus-stealing |

## 11. Testing approach

Per [../07-quality/01-testing-strategy.md](../07-quality/01-testing-strategy.md):

- **Automated**
  - *Token-contrast test:* asserts every theme's text/UI/graphic token pairs meet the WCAG ratios in §5.
  - *Accessible-name coverage test:* a `pytest-qt` sweep instantiates each screen and asserts every focusable, non-decorative widget has a non-empty accessible name (icon-only controls fail the build otherwise).
  - *Tab-order test:* asserts a sane, no-trap focus order for key screens.
  - *Keyboard-operability test:* drives core flows (open → validate → fix → export) entirely via key events.
  - *Reduced-motion test:* asserts animations are disabled when the flag is set.
- **Manual / assisted**
  - Screen-reader smoke passes with NVDA, VoiceOver, and Orca on each release, following a scripted checklist (announce issue selection, fix applied, validation complete, export result).
  - High-contrast and 200% font-scale visual review per screen.
  - Color-vision simulation review of severity/diff palettes.
- **Definition of done:** a new screen ships only with a completed component-accessibility checklist (§10) entry and passing automated a11y tests.

## 12. Open questions / future

- **WCAG 2.2 AAA** options (7:1 contrast theme, expanded target sizes) as opt-in — partially covered by HC themes; formalize later.
- **Voice control** (Windows Voice Access / macOS Voice Control) interaction polish for custom widgets.
- **Accessibility of plugin-contributed UI** — plugins must meet the same checklist; an automated check over plugin widgets is future work (see [../04-plugins/03-plugin-lifecycle-and-security.md](../04-plugins/03-plugin-lifecycle-and-security.md)).
- **Braille display** review beyond standard screen-reader text output.
- **Localization/RTL:** not in MVP scope; layouts use Qt layout managers to ease future RTL mirroring.
