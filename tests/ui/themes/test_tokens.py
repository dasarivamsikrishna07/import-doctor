"""Tests for design tokens, theme resolution, and QSS rendering (Qt-free)."""

from __future__ import annotations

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
