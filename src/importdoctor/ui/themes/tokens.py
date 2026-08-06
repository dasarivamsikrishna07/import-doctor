"""Design-system tokens: colors, spacing, typography, and colorblind-safe severity palette.

Pure data (no Qt), so the token model and theme resolution are fully unit-testable. Widgets never
hard-code hex/pixels — everything resolves through a named token (design doc §1/§2). Themes are
just token value sets. Severity colors are colorblind-safe and always paired with a distinct icon
shape so meaning never depends on hue alone (design doc §4, accessibility). See
``docs/05-ui-ux/02-design-system-and-theming.md``.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from enum import Enum


class Theme(Enum):
    """User-selectable theme. ``SYSTEM`` follows the OS light/dark preference."""

    LIGHT = "light"
    DARK = "dark"
    HIGH_CONTRAST = "high_contrast"
    SYSTEM = "system"


class Density(Enum):
    """Row/spacing density (design doc §10)."""

    COMFORTABLE = "comfortable"
    COMPACT = "compact"


# Colorblind-safe severity icon shapes (never rely on color alone — design doc §4).
SEVERITY_ICONS: dict[str, str] = {
    "error": "✕",
    "warning": "△",
    "info": "ⓘ",
}


@dataclass(frozen=True, slots=True)
class ThemeTokens:
    """A resolved set of design tokens for one theme.

    ``colors`` holds semantic (Tier 2) tokens keyed like ``bg.surface`` / ``severity.error.fg``;
    ``spacing``/``radius``/``font`` hold numeric scales. :meth:`flat` produces the ``group.key``
    lookup consumed by the QSS templater.
    """

    name: str
    is_dark: bool
    colors: dict[str, str]
    spacing: dict[str, int] = field(default_factory=dict)
    radius: dict[str, int] = field(default_factory=dict)
    font: dict[str, int] = field(default_factory=dict)

    def flat(self) -> dict[str, str]:
        """Flatten every token to a ``group.key -> str`` map for ``{group.key}`` substitution."""
        out: dict[str, str] = {}
        for key, value in self.colors.items():
            out[f"color.{key}"] = value
        for key, num in self.spacing.items():
            out[f"spacing.{key}"] = str(num)
        for key, num in self.radius.items():
            out[f"radius.{key}"] = str(num)
        for key, num in self.font.items():
            out[f"font.{key}"] = str(num)
        return out


def scale_fonts(tokens: ThemeTokens, scale: float) -> ThemeTokens:
    """A copy of ``tokens`` with every font size multiplied by ``scale`` (min 1px).

    Qt-free so it stays unit-testable alongside the rest of the token layer.
    """
    if scale == 1.0:
        return tokens
    scaled = {key: max(1, round(size * scale)) for key, size in tokens.font.items()}
    return replace(tokens, font=scaled)


_SPACING = {"xs": 2, "sm": 4, "md": 8, "lg": 16, "xl": 24}
_RADIUS = {"sm": 3, "md": 6, "lg": 10}
_FONT = {"caption": 11, "body": 13, "subtitle": 15, "title": 20, "display": 40}

_LIGHT = ThemeTokens(
    name="Light",
    is_dark=False,
    colors={
        "bg.surface": "#FFFFFF",
        "bg.subtle": "#F5F6F8",
        "text.primary": "#1A1D21",
        "text.secondary": "#5A6169",
        "border.subtle": "#D9DDE2",
        "accent.default": "#0072B2",
        "severity.error.fg": "#B42318",
        "severity.error.bg": "#FEECEB",
        "severity.warning.fg": "#9A6700",
        "severity.warning.bg": "#FFF6E5",
        "severity.info.fg": "#1257B5",
        "severity.info.bg": "#E8F1FE",
    },
    spacing=_SPACING,
    radius=_RADIUS,
    font=_FONT,
)

_DARK = ThemeTokens(
    name="Dark",
    is_dark=True,
    colors={
        "bg.surface": "#1B1E23",
        "bg.subtle": "#23272E",
        "text.primary": "#E6E9ED",
        "text.secondary": "#A0A7B0",
        "border.subtle": "#333941",
        "accent.default": "#5C9BF0",
        "severity.error.fg": "#FF6B5E",
        "severity.error.bg": "#3A1714",
        "severity.warning.fg": "#E8B45A",
        "severity.warning.bg": "#332611",
        "severity.info.fg": "#5C9BF0",
        "severity.info.bg": "#13243B",
    },
    spacing=_SPACING,
    radius=_RADIUS,
    font=_FONT,
)

_HIGH_CONTRAST = ThemeTokens(
    name="High Contrast Dark",
    is_dark=True,
    colors={
        "bg.surface": "#000000",
        "bg.subtle": "#000000",
        "text.primary": "#FFFFFF",
        "text.secondary": "#FFFFFF",
        "border.subtle": "#FFFFFF",
        "accent.default": "#3AB0FF",
        "severity.error.fg": "#FF8A80",
        "severity.error.bg": "#000000",
        "severity.warning.fg": "#FFD166",
        "severity.warning.bg": "#000000",
        "severity.info.fg": "#7EC8FF",
        "severity.info.bg": "#000000",
    },
    spacing=_SPACING,
    radius=_RADIUS,
    font=_FONT,
)

THEMES: dict[Theme, ThemeTokens] = {
    Theme.LIGHT: _LIGHT,
    Theme.DARK: _DARK,
    Theme.HIGH_CONTRAST: _HIGH_CONTRAST,
}


def resolve_theme(selected: Theme, *, system_is_dark: bool) -> Theme:
    """Resolve ``SYSTEM`` to a concrete theme from the OS preference; others pass through."""
    if selected is Theme.SYSTEM:
        return Theme.DARK if system_is_dark else Theme.LIGHT
    return selected


def tokens_for(selected: Theme, *, system_is_dark: bool = False) -> ThemeTokens:
    """Return the concrete :class:`ThemeTokens` for a selection (resolving ``SYSTEM``)."""
    return THEMES[resolve_theme(selected, system_is_dark=system_is_dark)]
