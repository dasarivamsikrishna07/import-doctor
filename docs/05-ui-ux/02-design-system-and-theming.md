# Design System and Theming

**Document:** 05-ui-ux/02-design-system-and-theming.md
**Status:** Draft v1.0
**Last updated:** 2026-06-28
**Related:** [01-ui-architecture.md](01-ui-architecture.md), [03-screens-and-layouts.md](03-screens-and-layouts.md), [05-accessibility.md](05-accessibility.md), [06-diff-viewer-ui.md](06-diff-viewer-ui.md), [../02-architecture/10-configuration.md](../02-architecture/10-configuration.md)

## Purpose

This document defines Import Doctor's design system: a token-based foundation (color, typography, spacing, elevation, radius, motion, iconography, severity colors) and the QSS (Qt Style Sheets) architecture that implements it. It specifies the Light, Dark, High-Contrast, and System-follow themes, how themes are defined, loaded, switched at runtime, and persisted, and how density options work. The goal is a consistent, accessible, professional visual language that a single styling layer can enforce across every screen.

## Table of Contents

1. [Principles](#1-principles)
2. [Token model](#2-token-model)
3. [Color tokens](#3-color-tokens)
4. [Severity & semantic colors (colorblind-safe)](#4-severity--semantic-colors-colorblind-safe)
5. [Typography scale](#5-typography-scale)
6. [Spacing, sizing, radius](#6-spacing-sizing-radius)
7. [Elevation & shadows](#7-elevation--shadows)
8. [Iconography](#8-iconography)
9. [Motion tokens](#9-motion-tokens)
10. [Density options](#10-density-options)
11. [QSS architecture](#11-qss-architecture)
12. [Theme definition, loading, switching, persistence](#12-theme-definition-loading-switching-persistence)
13. [Component style catalog](#13-component-style-catalog)
14. [Configuration keys](#14-configuration-keys)
15. [Open questions / future](#15-open-questions--future)

---

## 1. Principles

1. **Tokens first.** No widget hard-codes a hex value, pixel padding, or font size. Everything resolves through a named token. Themes are just token value sets.
2. **Single styling layer.** Visuals are applied centrally via a generated QSS string + a `QPalette`, not scattered `setStyleSheet` calls on individual widgets.
3. **Accessible by default.** Contrast targets meet WCAG 2.2 AA (see [05-accessibility.md](05-accessibility.md)); severity signaling never relies on color alone.
4. **Native-respecting.** System-follow honors OS light/dark and (where exposed) accent color, so the app feels native on Windows, macOS, and Linux.
5. **Runtime switchable.** Theme and density change live, with no restart, and persist across launches.

## 2. Token model

Tokens are layered in three tiers so themes stay maintainable:

```
Tier 1: PRIMITIVES      raw scales: gray.50..gray.900, blue.500, size.4, etc.
            │ (referenced by)
Tier 2: SEMANTIC TOKENS  role-named: bg.surface, text.primary, border.subtle,
            │            severity.error, accent.default  (these are themed)
            │ (consumed by)
Tier 3: COMPONENT TOKENS  button.bg.hover, grid.header.bg, chip.border  (optional;
                          default to semantic tokens, overridable per component)
```

A **theme** supplies values for Tier-1 primitives and any Tier-2 overrides. The QSS generator and `QPalette` builder consume **only Tier-2/Tier-3 semantic names**, so adding a theme never requires editing component styles.

Token data structure (illustrative):

```python
@dataclass(frozen=True)
class ThemeTokens:
    name: str                      # "Light" | "Dark" | "High Contrast Dark" ...
    is_dark: bool
    primitives: dict[str, str]     # "gray.100" -> "#F2F4F7"
    semantic: dict[str, str]       # "bg.surface" -> "{gray.0}" (ref) or literal
    # resolved at load time into a flat dict[str, QColor/str]
```

Token references use `{token.name}` interpolation, resolved once at theme-load time into a flat lookup used by both the QSS templater and the palette builder.

## 3. Color tokens

Semantic color tokens (Tier 2). Values shown for Light and Dark; High-Contrast variants in §4/§13. All pairs are validated against WCAG contrast targets in CI (a token-contrast test).

| Semantic token | Role | Light | Dark |
|----------------|------|-------|------|
| `bg.app` | App/window background | `#FFFFFF` | `#1A1D21` |
| `bg.surface` | Panels, cards, dialogs | `#F7F8FA` | `#22262B` |
| `bg.surface.raised` | Menus, popovers, palette | `#FFFFFF` | `#2A2F36` |
| `bg.inset` | Wells, inputs, grid body | `#FFFFFF` | `#1E2227` |
| `bg.hover` | Hover state fill | `#EEF1F5` | `#2E343C` |
| `bg.selected` | Selected row/item fill | `#E5EEFB` | `#163055` |
| `bg.selected.inactive` | Selection when not focused | `#ECEFF3` | `#283039` |
| `text.primary` | Default text | `#1A1D21` | `#E6E9ED` |
| `text.secondary` | Muted/labels | `#5B6470` | `#9AA4B0` |
| `text.disabled` | Disabled text | `#A0A8B2` | `#5C6470` |
| `text.onAccent` | Text on accent fills | `#FFFFFF` | `#FFFFFF` |
| `text.link` | Links/affordances | `#1666D4` | `#5C9BF0` |
| `border.subtle` | Hairlines, dividers | `#E2E6EB` | `#343A42` |
| `border.default` | Input/control borders | `#C7CDD4` | `#444C55` |
| `border.strong` | Emphasis borders | `#9AA4B0` | `#5C6470` |
| `border.focus` | Keyboard focus ring | `#1666D4` | `#7FB0F5` |
| `accent.default` | Primary accent (buttons, toggles) | `#1666D4` | `#3B82F6` |
| `accent.hover` | Accent hover | `#1257B5` | `#5C9BF0` |
| `accent.pressed` | Accent pressed | `#0F4A99` | `#2E6FD6` |
| `accent.subtle` | Accent tint background | `#E5EEFB` | `#16243B` |
| `scrollbar.thumb` | Scrollbar thumb | `#C7CDD4` | `#444C55` |
| `overlay.scrim` | Modal scrim | `rgba(16,20,26,0.45)` | `rgba(0,0,0,0.55)` |

The `QPalette` roles (`Window`, `Base`, `Text`, `Button`, `Highlight`, `HighlightedText`, `Link`, `ToolTipBase`) are derived from these so native widgets and non-QSS-styled chrome stay consistent.

## 4. Severity & semantic colors (colorblind-safe)

Severity colors are chosen for distinguishability under the common color-vision deficiencies (protanopia/deuteranopia/tritanopia). **Color is always paired with a distinct icon shape and text label** so meaning never depends on hue alone (see [05-accessibility.md](05-accessibility.md)).

| Severity / status | Icon shape | Light fg | Light bg (tint) | Dark fg | Dark bg (tint) |
|-------------------|-----------|----------|-----------------|---------|----------------|
| `severity.error` (ERROR) | ✕ in filled circle | `#B42318` | `#FEECEB` | `#FF6B5E` | `#3A1714` |
| `severity.warning` (WARNING) | △ triangle | `#9A6700` (amber) | `#FFF6E5` | `#E8B45A` | `#332611` |
| `severity.info` (INFO) | ⓘ circle | `#1257B5` (blue) | `#E8F1FE` | `#5C9BF0` | `#13243B` |
| `status.success` (Fixed/Passed) | ✓ check | `#197A3E` | `#E7F6EC` | `#5FC487` | `#10301D` |
| `status.staged` (Uncommitted) | ◐ half-fill / dashed | `#7A3FB5` (violet) | `#F3ECFB` | `#B790E8` | `#241733` |
| `status.ignored` | ⊘ slashed | `#5B6470` | `#EEF1F5` | `#9AA4B0` | `#2A2F36` |

Notes:

- The amber/blue/red triad avoids the red-green confusion line; warning leans amber (yellow-orange), not green.
- **Staged** changes use violet to clearly differ from "fixed/committed" green — important in the diff viewer (see [06-diff-viewer-ui.md](06-diff-viewer-ui.md)).
- Diff-cell semantics map to these: changed=staged violet (preview) → success green on commit; reverted returns to neutral.
- An optional **"high-saturation / pattern" mode** (accessibility setting) adds diagonal hatching to severity cell backgrounds for users who request non-color cues everywhere.

## 5. Typography scale

A single UI typeface plus a monospace face for values/diffs. Sizes follow a modular scale; line-heights chosen for dense tabular data.

| Token | Role | Size (Comfortable) | Weight | Line height |
|-------|------|--------------------|--------|-------------|
| `font.display` | Welcome/empty hero | 24 px | 600 | 32 px |
| `font.title` | Dialog titles, section headers | 18 px | 600 | 26 px |
| `font.subtitle` | Panel titles | 14 px | 600 | 20 px |
| `font.body` | Default UI text | 13 px | 400 | 19 px |
| `font.bodyStrong` | Emphasis | 13 px | 600 | 19 px |
| `font.caption` | Secondary labels, hints | 12 px | 400 | 16 px |
| `font.micro` | Badges, chips, counts | 11 px | 500 | 14 px |
| `font.mono` | Cell values, diffs, code | 12.5 px | 400 | 18 px |

Typeface selection (with graceful fallbacks):

- **UI:** "Inter" → platform default (Segoe UI Variable / SF Pro Text / system sans) via `QFont` fallback chain.
- **Mono:** "JetBrains Mono" → "Cascadia Code" → "SF Mono" → "DejaVu Sans Mono".

Fonts are not bundled by default to keep the installer lean and respect licensing; the system fallback guarantees a sane look. Bundling Inter/JetBrains Mono is an installer option. All sizes scale with the font-scale setting (see §10 and [05-accessibility.md](05-accessibility.md)).

## 6. Spacing, sizing, radius

A 4 px base grid.

| Token | Value (Comfortable) | Use |
|-------|---------------------|-----|
| `space.0` | 0 | reset |
| `space.1` | 4 px | tight inner gaps |
| `space.2` | 8 px | default control padding |
| `space.3` | 12 px | between related controls |
| `space.4` | 16 px | panel padding |
| `space.5` | 24 px | section spacing |
| `space.6` | 32 px | large gaps, empty-state |
| `radius.sm` | 4 px | inputs, chips |
| `radius.md` | 6 px | buttons, cards |
| `radius.lg` | 10 px | dialogs, popovers |
| `radius.pill` | 999 px | filter chips, badges |
| `control.height.sm` | 24 px | compact rows, chips |
| `control.height.md` | 32 px | default buttons/inputs |
| `control.height.lg` | 40 px | primary CTA |
| `grid.row.height` | 28 px | data-grid / issue-list row |
| `border.width.hair` | 1 px | dividers |
| `border.width.focus` | 2 px | focus ring |

## 7. Elevation & shadows

Qt Widgets shadow support is limited; elevation is conveyed primarily through **surface color steps + borders**, with `QGraphicsDropShadowEffect` reserved for floating overlays (command palette, popovers, menus) where performance allows.

| Token | Treatment | Used by |
|-------|-----------|---------|
| `elevation.0` | flat, `border.subtle` | panels, docks |
| `elevation.1` | `bg.surface.raised` + 1px border | dropdowns, tooltips |
| `elevation.2` | raised surface + soft drop shadow (blur 16, y 4, 22% alpha) | command palette, modal dialogs |
| `elevation.3` | strongest shadow (blur 28, y 8) | rarely; transient overlays |

Drop shadows are disabled automatically under **reduced-motion / low-performance** settings and under High-Contrast themes (which rely on strong borders instead).

## 8. Iconography

- **Style:** single-weight line icons, 1.5 px stroke, on a 20×20 / 24×24 grid; geometric, neutral.
- **Format:** SVG, recolored at runtime to the active theme's `text.secondary` / `accent` / severity tokens via QSS `color`/`fill` substitution (icons are loaded through a theming-aware `IconProvider` that caches per-theme rasterizations at the current device pixel ratio).
- **Severity icons are shape-distinct** (✕ / △ / ⓘ / ✓) as in §4, never differentiated by color alone.
- **High-DPI:** SVG source guarantees crispness at any `devicePixelRatio`; rasterized caches keyed by (icon, color, dpr).
- **Library:** a curated internal set (open/save/export/undo/redo/filter/group/search/fix/wand/duplicate/schema/plugin/settings + the severity/status set). Plugins may ship icons but must pass the same recoloring contract.

## 9. Motion tokens

Motion is subtle and purposeful; everything respects the reduced-motion setting (see [05-accessibility.md](05-accessibility.md)).

| Token | Duration | Easing | Use |
|-------|----------|--------|-----|
| `motion.instant` | 0 ms | — | reduced-motion fallback for all |
| `motion.fast` | 120 ms | ease-out | hover, focus ring, chip add/remove |
| `motion.base` | 180 ms | ease-in-out | panel/dock show-hide, palette open |
| `motion.slow` | 240 ms | ease-in-out | tab transitions (optional) |
| `motion.progress` | continuous | linear | indeterminate progress only |

When reduced motion is on, all non-essential animations collapse to `motion.instant`; only progress indicators remain (and may switch to a non-animated determinate style where possible).

## 10. Density options

Two densities (a third "Spacious" optional), changing spacing, control heights, row heights, and base font — all by swapping a density token set, no layout code changes.

| Token (overridden by density) | Comfortable (default) | Compact |
|-------------------------------|-----------------------|---------|
| `font.body` | 13 px | 12 px |
| `grid.row.height` | 28 px | 22 px |
| `control.height.md` | 32 px | 26 px |
| `space.2` (control padding) | 8 px | 6 px |
| `space.4` (panel padding) | 16 px | 10 px |

An independent **font-scale** multiplier (0.85×–2.0×, default 1.0×) multiplies all `font.*` sizes (and proportionally control/row heights) for low-vision users; it composes with density. Both are runtime-switchable and persisted.

## 11. QSS architecture

### 11.1 Pipeline

```
theme tokens (json) ─┐
density tokens ──────┼─► TokenResolver ─► flat dict[str, value]
font-scale ──────────┘                         │
                                               ▼
                       qss/*.template  ──►  QssTemplater (substitute {token})
                                               │
                                               ▼
                          single QSS string  ─► QApplication.setStyleSheet()
                                               +
                          QPalette built from semantic tokens ─► app.setPalette()
                          IconProvider re-theme ─► icon cache rebuilt
```

### 11.2 Layout of `ui/theming/qss/`

QSS is authored as **partials** that use `{token}` placeholders, concatenated in order, then templated:

```
qss/
├── _reset.template.qss        # baseline: fonts, default colors
├── _buttons.template.qss
├── _inputs.template.qss
├── _itemviews.template.qss    # QTableView/QTreeView/QListView, headers, selection
├── _scrollbars.template.qss
├── _docks_tabs.template.qss
├── _menus_toolbar.template.qss
├── _chips_badges.template.qss
├── _dialogs.template.qss
├── _diff.template.qss         # diff viewer specifics (see 06-diff-viewer-ui.md)
└── _statusbar_progress.template.qss
```

Example partial fragment:

```css
QPushButton {
    background: {accent.default};
    color: {text.onAccent};
    border: none;
    border-radius: {radius.md};
    min-height: {control.height.md};
    padding: 0 {space.3};
    font-size: {font.body.size};
}
QPushButton:hover   { background: {accent.hover}; }
QPushButton:pressed { background: {accent.pressed}; }
QPushButton:disabled{ background: {bg.hover}; color: {text.disabled}; }
QPushButton:focus   { outline: none; border: {border.width.focus}px solid {border.focus}; }
```

Rules:

- **Only semantic/component tokens** appear in templates — never raw hex.
- Per-cell/per-row dynamic colors (issue badges, diff highlights) are **not** done in QSS; they are returned by the Qt models via `BackgroundRole`/`ForegroundRole`, drawing from the same resolved token table (so the theme manager exposes a `color(token)` accessor for models and delegates).
- Custom-painted widgets (gauges, sparklines, diff gutters) read tokens through the same accessor in their `paintEvent`.

## 12. Theme definition, loading, switching, persistence

### 12.1 Built-in themes

| Theme id | Description |
|----------|-------------|
| `light` | Default light. |
| `dark` | Default dark. |
| `hc-light` | High-contrast light (AAA-leaning, strong borders, no shadows). |
| `hc-dark` | High-contrast dark. |
| `system` | Follow OS: resolves to `light`/`dark` (and HC variants if the OS reports high-contrast). |

Themes are JSON token files under `ui/theming/themes/`; users/plugins may add custom theme JSON in the user data dir (discovered at startup).

### 12.2 `ThemeManager`

```python
class ThemeManager(QObject):
    themeChanged = Signal(str)               # theme id

    def available_themes(self) -> list[ThemeInfo]: ...
    def current(self) -> str: ...
    def set_theme(self, theme_id: str) -> None: ...      # live apply + persist
    def set_density(self, density: str) -> None: ...
    def set_font_scale(self, scale: float) -> None: ...
    def color(self, token: str) -> QColor: ...           # for models/delegates
    def metric(self, token: str) -> int: ...
    def follow_system(self, enabled: bool) -> None: ...
```

### 12.3 Runtime switching

`set_theme()`:

1. Loads + resolves tokens (theme × density × font-scale).
2. Rebuilds the QSS string and calls `QApplication.setStyleSheet()`.
3. Rebuilds and applies the `QPalette`.
4. Triggers `IconProvider` to repaint its cache for the new theme.
5. Emits `themeChanged`; models/delegates that cache colors refresh via the signal and call `dataChanged`/`update()`.

No restart required. Switching is near-instant; for very large grids the visible viewport repaints immediately and off-screen content lazily.

### 12.4 System-follow

When `system` is active, `ThemeManager` listens to OS theme-change notifications (Qt 6.5+ `QStyleHints.colorSchemeChanged`) and re-resolves to the matching built-in variant automatically. If the OS reports a high-contrast scheme, the corresponding `hc-*` theme is chosen.

### 12.5 Persistence

Theme, density, font-scale, follow-system, and reduced-motion/pattern-fill flags persist via the `ConfigStore` (QSettings) under `ui/theme/*` keys (see [../02-architecture/10-configuration.md](../02-architecture/10-configuration.md)). Settings restore at startup before the main window is shown, so there is no flash of the wrong theme.

## 13. Component style catalog

Summary of styled components and their key tokens (full pixel specs live in the QSS partials):

| Component | Key tokens | Notes |
|-----------|-----------|-------|
| Buttons (primary/secondary/ghost/danger) | `accent.*`, `bg.surface`, `severity.error` | danger uses error palette for destructive actions |
| Inputs / combo / spin | `bg.inset`, `border.default`, `border.focus` | 2px focus ring on keyboard focus |
| Data grid / item views | `bg.inset`, `bg.selected`, `border.subtle`, `grid.row.height` | header `bg.surface`; alternating-row tint optional |
| Filter chips / badges | `radius.pill`, `accent.subtle`, severity tints | removable chips show ✕ affordance |
| Docks & tabs | `bg.surface`, `border.subtle`, `accent.default` (active tab underline) | active tab gets 2px accent underline |
| Menus / toolbar / palette | `bg.surface.raised`, `elevation.1/2` | palette uses `elevation.2` + soft shadow |
| Dialogs | `bg.surface`, `overlay.scrim`, `radius.lg` | scrim dims app behind modal |
| Status bar & progress | `bg.surface`, `accent.default` | determinate/indeterminate progress |
| Health gauge / sparkline (custom-painted) | severity/status colors, `text.secondary` | reads tokens via `ThemeManager.color()` |
| Diff cells (model-driven) | `status.staged`, `status.success`, `severity.error` | see [06-diff-viewer-ui.md](06-diff-viewer-ui.md) |

High-Contrast themes additionally: thicken borders to 2 px, remove tints in favor of solid borders, disable shadows, and use maximum-contrast text pairs.

## 14. Configuration keys

| Key | Type | Default | Meaning |
|-----|------|---------|---------|
| `ui/theme/id` | string | `system` | active theme or `system` |
| `ui/theme/followSystem` | bool | `true` | auto-track OS scheme |
| `ui/theme/density` | enum | `comfortable` | `comfortable` \| `compact` \| `spacious` |
| `ui/theme/fontScale` | float | `1.0` | 0.85–2.0 |
| `ui/theme/reducedMotion` | bool | `false` | overrides; also auto-true if OS requests |
| `ui/theme/patternFill` | bool | `false` | add hatching to severity backgrounds |
| `ui/theme/customDir` | path | user-data | extra theme JSON location |

## 15. Open questions / future

- **Per-session theme override** (e.g. a "review mode" high-contrast for diffing) — deferred.
- **User-editable theme builder UI** vs hand-edited JSON — JSON only for v1.
- **Accent-color personalization** (pick custom accent) — feasible via a single primitive override; gated on contrast validation.
- **Bundled fonts toggle** in the installer — to be finalized with packaging ([../08-delivery/01-packaging-and-distribution.md](../08-delivery/01-packaging-and-distribution.md)).
