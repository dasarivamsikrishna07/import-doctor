"""Tests for the shortcut manager and command registry (Modules 30-31)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QWidget
from pytestqt.qtbot import QtBot

from importdoctor.infrastructure.persistence.config_store import FileConfigStore
from importdoctor.ui.app.command_router import CommandRegistry
from importdoctor.ui.app.shortcuts import Command, ShortcutManager


def _cmd(cid: str, seq: str, calls: list[str]) -> Command:
    return Command(cid, cid.title(), seq, lambda: calls.append(cid))


def test_shortcut_registers_and_uses_default(qtbot: QtBot) -> None:
    host = QWidget()
    qtbot.addWidget(host)
    mgr = ShortcutManager(host)
    calls: list[str] = []
    mgr.register(_cmd("save", "Ctrl+S", calls))
    assert mgr.binding("save") == "Ctrl+S"
    assert [c.command_id for c in mgr.commands()] == ["save"]


def test_shortcut_rebind_persists(qtbot: QtBot, tmp_path: Path) -> None:
    host = QWidget()
    qtbot.addWidget(host)
    store = FileConfigStore(tmp_path / "config.json")
    mgr = ShortcutManager(host, store)
    mgr.register(_cmd("open", "Ctrl+O", []))
    mgr.rebind("open", "Ctrl+Shift+O")
    assert mgr.binding("open") == "Ctrl+Shift+O"
    # A fresh manager reads the persisted override.
    mgr2 = ShortcutManager(QWidget(), store)
    mgr2.register(_cmd("open", "Ctrl+O", []))
    assert mgr2.binding("open") == "Ctrl+Shift+O"


def test_shortcut_rebind_unknown_raises(qtbot: QtBot) -> None:
    host = QWidget()
    qtbot.addWidget(host)
    mgr = ShortcutManager(host)
    import pytest

    with pytest.raises(KeyError):
        mgr.rebind("missing", "Ctrl+X")


def test_shortcut_activation_runs_handler(qtbot: QtBot) -> None:
    host = QWidget()
    qtbot.addWidget(host)
    host.show()
    mgr = ShortcutManager(host)
    calls: list[str] = []
    mgr.register(_cmd("go", "Ctrl+G", calls))
    mgr._shortcuts["go"].activated.emit()
    assert calls == ["go"]


def test_command_registry_runs_and_orders(qtbot: QtBot) -> None:
    registry = CommandRegistry()
    calls: list[str] = []
    registry.register(_cmd("zeta", "Ctrl+Z", calls))
    registry.register(_cmd("alpha", "Ctrl+A", calls))
    assert [c.command_id for c in registry.all_commands()] == ["alpha", "zeta"]
    assert registry.run("alpha") is True
    assert calls == ["alpha"]
    assert registry.run("nope") is False


def test_command_registry_run_emits(qtbot: QtBot) -> None:
    registry = CommandRegistry()
    registry.register(_cmd("x", "Ctrl+X", []))
    with qtbot.waitSignal(registry.commandRun, timeout=1000) as blocker:
        registry.run("x")
    assert blocker.args == ["x"]
