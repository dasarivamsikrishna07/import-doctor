"""Tests for :class:`FileConfigStore` (typed reads, atomic writes, corruption handling)."""

from __future__ import annotations

from pathlib import Path

from importdoctor.infrastructure.persistence.config_store import (
    FileConfigStore,
    new_install_id,
)


def _store(tmp_path: Path) -> FileConfigStore:
    return FileConfigStore(tmp_path / "config.json")


def test_set_get_roundtrip_and_persistence(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    store = FileConfigStore(path)
    store.set("ui/theme", "dark")
    store.set("recent/max", 20)
    # A fresh instance reads the persisted values.
    reopened = FileConfigStore(path)
    assert reopened.get_str("ui/theme") == "dark"
    assert reopened.get_int("recent/max") == 20


def test_defaults_when_missing(tmp_path: Path) -> None:
    store = _store(tmp_path)
    assert store.get_str("missing", "d") == "d"
    assert store.get_int("missing", 7) == 7
    assert store.get_float("missing", 1.5) == 1.5
    assert store.get_bool("missing", True) is True
    assert store.get_json("missing", []) == []


def test_get_int_coerces_and_falls_back(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.set("n", "42")
    assert store.get_int("n", 0) == 42
    store.set("bad", "notint")
    assert store.get_int("bad", -1) == -1
    store.set("flag", True)  # bool is not a valid int value
    assert store.get_int("flag", 5) == 5


def test_get_float_coerces_and_falls_back(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.set("f", "3.14")
    assert store.get_float("f", 0.0) == 3.14
    store.set("i", 2)
    assert store.get_float("i", 0.0) == 2.0
    store.set("bad", "x")
    assert store.get_float("bad", 9.9) == 9.9
    store.set("flag", False)
    assert store.get_float("flag", 1.0) == 1.0


def test_get_bool_normalizes_various(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.set("a", "true")
    store.set("b", "0")
    store.set("c", 1)
    store.set("d", "on")
    store.set("e", ["not", "bool"])
    assert store.get_bool("a", False) is True
    assert store.get_bool("b", True) is False
    assert store.get_bool("c", False) is True
    assert store.get_bool("d", False) is True
    assert store.get_bool("e", False) is False  # invalid type -> default


def test_get_str_falls_back_on_wrong_type(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.set("n", 5)
    assert store.get_str("n", "d") == "d"


def test_get_json_structured(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.set("list", [1, 2, 3])
    store.set("map", {"a": 1})
    assert store.get_json("list") == [1, 2, 3]
    assert store.get_json("map") == {"a": 1}


def test_remove_and_contains(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.set("k", "v")
    assert store.contains("k") is True
    store.remove("k")
    assert store.contains("k") is False
    store.remove("k")  # idempotent


def test_keys_prefix_filtering(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.set("ui/theme", "dark")
    store.set("ui/density", "compact")
    store.set("engine/x", 1)
    assert store.keys("ui/") == ("ui/density", "ui/theme")
    assert set(store.keys()) == {"ui/theme", "ui/density", "engine/x"}


def test_atomic_write_leaves_no_temp(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.set("k", "v")
    assert not list(tmp_path.glob(".importdoctor-*.tmp"))


def test_corrupt_config_is_quarantined_and_starts_empty(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    path.write_text("{not valid json", encoding="utf-8")
    store = FileConfigStore(path)
    assert store.keys() == ()
    assert (tmp_path / "config.json.corrupt").exists()


def test_non_object_config_is_quarantined(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    path.write_text("[1, 2, 3]", encoding="utf-8")
    store = FileConfigStore(path)
    assert store.keys() == ()
    assert (tmp_path / "config.json.corrupt").exists()


def test_new_install_id_is_unique() -> None:
    assert new_install_id() != new_install_id()


def test_sync_failure_removes_temp(tmp_path: Path, monkeypatch) -> None:
    import importdoctor.infrastructure.persistence.config_store as mod

    store = FileConfigStore(tmp_path / "config.json")

    def boom(_src: object, _dst: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(mod.os, "replace", boom)
    try:
        store.set("k", "v")
    except OSError:
        pass
    assert not list(tmp_path.glob(".importdoctor-*.tmp"))
