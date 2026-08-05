"""Tests for the typed Settings facade and config migrations."""

from __future__ import annotations

from pathlib import Path

import pytest

from importdoctor.application.config import CONFIG_VERSION, DEFAULTS, Settings, migrate
from importdoctor.application.config.defaults import FONT_SCALE_MAX, FONT_SCALE_MIN
from importdoctor.infrastructure.persistence.config_store import FileConfigStore


def _settings(tmp_path: Path) -> tuple[Settings, FileConfigStore]:
    store = FileConfigStore(tmp_path / "config.json")
    return Settings(store), store


def test_defaults_are_read_when_unset(tmp_path: Path) -> None:
    settings, _ = _settings(tmp_path)
    assert settings.theme == "system"
    assert settings.recent_max == 15
    assert settings.validate_on_open is True
    assert settings.chunk_rows == DEFAULTS["performance/chunk_rows"]
    assert settings.dedup_fuzzy_threshold == 0.85
    assert settings.log_level == "info"
    assert settings.disabled_plugins == ()
    assert settings.allow_plugin_network is False


def test_typed_setters_persist(tmp_path: Path) -> None:
    settings, store = _settings(tmp_path)
    settings.theme = "dark"
    settings.first_run = False
    settings.font_scale = 1.4
    assert Settings(store).theme == "dark"
    assert Settings(store).first_run is False
    assert Settings(store).font_scale == 1.4


def test_font_scale_is_clamped(tmp_path: Path) -> None:
    settings, store = _settings(tmp_path)
    store.set("ui/font_scale", 5.0)
    assert settings.font_scale == FONT_SCALE_MAX
    store.set("ui/font_scale", 0.1)
    assert settings.font_scale == FONT_SCALE_MIN
    store.set("ui/font_scale", 1.25)
    assert settings.font_scale == 1.25


def test_disabled_plugins_reads_list(tmp_path: Path) -> None:
    settings, store = _settings(tmp_path)
    store.set("plugins/disabled", ["com.a", "com.b"])
    assert settings.disabled_plugins == ("com.a", "com.b")


def test_disabled_plugins_bad_type_is_empty(tmp_path: Path) -> None:
    settings, store = _settings(tmp_path)
    store.set("plugins/disabled", "not-a-list")
    assert settings.disabled_plugins == ()


def test_disabled_rules_round_trip(tmp_path: Path) -> None:
    settings, store = _settings(tmp_path)
    assert settings.disabled_rules == ()
    settings.disabled_rules = ("b.rule", "a.rule", "b.rule")
    # persisted, de-duplicated and sorted deterministically
    assert Settings(store).disabled_rules == ("a.rule", "b.rule")


def test_rule_params_round_trip(tmp_path: Path) -> None:
    settings, store = _settings(tmp_path)
    assert settings.rule_params == {}
    settings.rule_params = {"completeness.required_missing": {"required_columns": ["email"]}}
    assert Settings(store).rule_params == {
        "completeness.required_missing": {"required_columns": ["email"]}
    }


def test_rule_params_bad_type_is_empty(tmp_path: Path) -> None:
    settings, store = _settings(tmp_path)
    store.set("engine/rule_params", "not-a-dict")
    assert settings.rule_params == {}


def test_set_rejects_unknown_key(tmp_path: Path) -> None:
    settings, _ = _settings(tmp_path)
    with pytest.raises(KeyError, match="unknown configuration key"):
        settings.set("nonsense/key", 1)


def test_set_accepts_catalog_key(tmp_path: Path) -> None:
    settings, store = _settings(tmp_path)
    settings.set("engine/max_issues_per_rule", 42)
    assert store.get_int("engine/max_issues_per_rule") == 42


def test_get_json_defaults_from_catalog(tmp_path: Path) -> None:
    settings, _ = _settings(tmp_path)
    assert settings.get_json("recent/files") == []


def test_all_default_keys_are_typed_and_grouped() -> None:
    # Every catalog key is namespaced with a group prefix (config doc §5).
    assert all("/" in key for key in DEFAULTS)
    assert DEFAULTS["meta/config_version"] == CONFIG_VERSION


# --- migration ---


def test_migrate_fresh_store_sets_current_version(tmp_path: Path) -> None:
    store = FileConfigStore(tmp_path / "config.json")
    # A fresh store has no version; migrate is a no-op at v1 (>= CONFIG_VERSION).
    assert migrate(store) == CONFIG_VERSION


def test_migrate_leaves_newer_config_untouched(tmp_path: Path) -> None:
    store = FileConfigStore(tmp_path / "config.json")
    store.set("meta/config_version", CONFIG_VERSION + 5)
    assert migrate(store) == CONFIG_VERSION + 5
    assert store.get_int("meta/config_version") == CONFIG_VERSION + 5


def test_migrate_applies_ordered_steps(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from importdoctor.application.config import migrations as mod

    applied: list[int] = []

    def step_v1_to_v2(store: FileConfigStore) -> None:
        applied.append(2)
        store.set("engine/max_issues_per_rule", 999)

    def step_v2_to_v3(store: FileConfigStore) -> None:
        applied.append(3)

    monkeypatch.setattr(mod, "CONFIG_VERSION", 3)
    monkeypatch.setattr(mod, "MIGRATIONS", [step_v1_to_v2, step_v2_to_v3])
    store = FileConfigStore(tmp_path / "config.json")
    store.set("meta/config_version", 1)
    assert mod.migrate(store) == 3
    assert applied == [2, 3]
    assert store.get_int("meta/config_version") == 3
    assert store.get_int("engine/max_issues_per_rule") == 999


def test_remaining_typed_accessors(tmp_path: Path) -> None:
    settings, store = _settings(tmp_path)
    store.set("ui/high_contrast", True)
    store.set("performance/issue_batch_size", 250)
    store.set("recovery/enabled", False)
    store.set("recovery/autosave_interval_sec", 60)
    store.set("engine/max_issues_per_rule", 5)
    store.set("update/check_enabled", False)
    assert settings.high_contrast is True
    assert settings.issue_batch_size == 250
    assert settings.recovery_enabled is False
    assert settings.autosave_interval_sec == 60
    assert settings.max_issues_per_rule == 5
    assert settings.update_check_enabled is False
