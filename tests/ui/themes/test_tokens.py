"""Tests for design tokens, theme resolution, and QSS rendering (Qt-free)."""

from __future__ import annotations

import re

import pytest

from importdoctor.ui.themes import (
    SEVERITY_ICONS,
    THEMES,
    Theme,
    build_stylesheet,
    load_base_template,
    render_qss,
    resolve_theme,
    tokens_for,
)


def test_all_concrete_themes_defined() -> None:
    assert set(THEMES) == {Theme.LIGHT, Theme.DARK, Theme.HIGH_CONTRAST}
    assert THEMES[Theme.DARK].is_dark is True
    assert THEMES[Theme.LIGHT].is_dark is False


def test_severity_icons_never_rely_on_color_alone() -> None:
    assert set(SEVERITY_ICONS) == {"error", "warning", "info"}
    assert all(SEVERITY_ICONS.values())


def test_themes_share_the_same_semantic_token_keys() -> None:
    keys = [set(t.colors) for t in THEMES.values()]
    assert keys[0] == keys[1] == keys[2]  # no theme is missing a token


def test_resolve_system_follows_os_preference() -> None:
    assert resolve_theme(Theme.SYSTEM, system_is_dark=True) is Theme.DARK
    assert resolve_theme(Theme.SYSTEM, system_is_dark=False) is Theme.LIGHT
    assert resolve_theme(Theme.HIGH_CONTRAST, system_is_dark=True) is Theme.HIGH_CONTRAST


def test_tokens_for_resolves_system() -> None:
    assert tokens_for(Theme.SYSTEM, system_is_dark=True).is_dark is True
    assert tokens_for(Theme.LIGHT).name == "Light"


def test_flat_produces_prefixed_keys() -> None:
    flat = THEMES[Theme.LIGHT].flat()
    assert flat["color.bg.surface"] == "#FFFFFF"
    assert flat["spacing.md"] == "8"
    assert flat["radius.sm"] == "3"
    assert flat["font.body"] == "13"


def test_render_qss_substitutes_tokens() -> None:
    template = "QWidget { color: {color.text.primary}; padding: {spacing.md}px; }"
    rendered = render_qss(template, THEMES[Theme.DARK])
    assert "{color.text.primary}" not in rendered
    assert THEMES[Theme.DARK].colors["text.primary"] in rendered
    assert "padding: 8px" in rendered


def test_render_qss_raises_on_unknown_token() -> None:
    with pytest.raises(KeyError, match="unknown theme token"):
        render_qss("a { color: {color.does.not.exist}; }", THEMES[Theme.LIGHT])


def test_base_template_renders_for_every_theme() -> None:
    template = load_base_template()
    assert "{" in template  # the raw template has placeholders
    for theme in (Theme.LIGHT, Theme.DARK, Theme.HIGH_CONTRAST):
        qss = render_qss(template, THEMES[theme])
        # A fully-resolved stylesheet has no leftover {group.key} placeholders.
        assert "{color." not in qss
        assert "{spacing." not in qss


def test_build_stylesheet_end_to_end() -> None:
    light = build_stylesheet(Theme.LIGHT)
    dark = build_stylesheet(Theme.SYSTEM, system_is_dark=True)
    assert "#FFFFFF" in light
    assert light != dark  # themes produce different stylesheets


# --- the UI font-scale setting must actually reach the stylesheet ------------------------------


def test_scale_fonts_multiplies_every_size() -> None:
    from importdoctor.ui.themes.tokens import scale_fonts, tokens_for

    base = tokens_for(Theme.DARK)
    scaled = scale_fonts(base, 2.0)
    assert scaled.font == {key: size * 2 for key, size in base.font.items()}
    # Colours and spacing are untouched -- only type size scales.
    assert scaled.colors == base.colors
    assert scaled.spacing == base.spacing


def test_scale_of_one_is_the_same_tokens() -> None:
    from importdoctor.ui.themes.tokens import scale_fonts, tokens_for

    base = tokens_for(Theme.LIGHT)
    assert scale_fonts(base, 1.0) is base


def test_stylesheet_font_sizes_follow_the_scale() -> None:
    """The Preferences font scale had no effect: the stylesheet set a fixed px size on every
    widget, overriding the scaled application font."""
    import re

    from importdoctor.ui.themes.qss import build_stylesheet

    def sizes(scale: float) -> list[int]:
        css = build_stylesheet(Theme.DARK, font_scale=scale)
        return sorted({int(n) for n in re.findall(r"font-size: (\d+)px", css)})

    plain = sizes(1.0)
    doubled = sizes(2.0)
    assert plain, "the stylesheet should set font sizes at all"
    assert doubled == [size * 2 for size in plain]


def test_no_font_size_escapes_the_scale() -> None:
    """A literal px size in the template is one the accessibility setting cannot reach."""
    from importdoctor.ui.themes.qss import load_base_template

    template = load_base_template()
    literals = re.findall(r"font-size:\s*(\d+)px", template)
    assert literals == [], f"hard-coded font sizes bypass the scale: {literals}"
