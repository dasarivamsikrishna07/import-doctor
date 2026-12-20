"""Tests for the command palette, task center, and notifications (Modules 31-33)."""

from __future__ import annotations

from pytestqt.qtbot import QtBot

from importdoctor.ui.app.command_router import CommandRegistry
from importdoctor.ui.app.shortcuts import Command
from importdoctor.ui.views.command_palette import CommandPalette
from importdoctor.ui.views.notifications import NotificationCenter, NotificationLevel
from importdoctor.ui.views.task_center import TaskCenter
from importdoctor.ui.workers.task_manager import TaskManager
from importdoctor.ui.workers.worker import Worker

# --- Command Palette ---


def _registry(calls: list[str]) -> CommandRegistry:
    reg = CommandRegistry()
    reg.register(Command("open", "Open File", "Ctrl+O", lambda: calls.append("open")))
    reg.register(Command("export", "Export Data", "Ctrl+E", lambda: calls.append("export")))
    return reg


def test_palette_lists_all_commands(qtbot: QtBot) -> None:
    palette = CommandPalette(_registry([]))
    qtbot.addWidget(palette)
    assert palette.visible_count() == 2


def test_palette_filters(qtbot: QtBot) -> None:
    palette = CommandPalette(_registry([]))
    qtbot.addWidget(palette)
    palette._search.setText("export")
    assert palette.visible_count() == 1


def test_palette_choose_runs_command(qtbot: QtBot) -> None:
    calls: list[str] = []
    palette = CommandPalette(_registry(calls))
    qtbot.addWidget(palette)
    with qtbot.waitSignal(palette.commandChosen, timeout=1000) as blocker:
        palette._list.itemActivated.emit(palette._list.item(0))
    assert blocker.args[0] in {"open", "export"}
    assert len(calls) == 1


# --- Task Center ---


class _Blocker(Worker):
    def execute(self) -> object:
        while not self._token.is_cancelled():
            pass
        from importdoctor.domain.errors import OperationCancelled

        raise OperationCancelled("stopped")


def test_task_center_tracks_active_tasks(qtbot: QtBot) -> None:
    manager = TaskManager()
    center = TaskCenter(manager)
    qtbot.addWidget(center)
    assert center.active_count() == 0
    handle = manager.submit(_Blocker(), kind="validate")
    qtbot.waitUntil(lambda: center.active_count() == 1, timeout=2000)
    # Cancel and let it finish so the process stays clean.
    with qtbot.waitSignal(manager.taskFailed, timeout=3000):
        manager.cancel(handle.id)
    qtbot.waitUntil(lambda: center.active_count() == 0, timeout=2000)


def test_task_center_cancel_all(qtbot: QtBot) -> None:
    manager = TaskManager()
    center = TaskCenter(manager)
    qtbot.addWidget(center)
    handle = manager.submit(_Blocker(), kind="parse")
    qtbot.waitUntil(lambda: center.active_count() == 1, timeout=2000)
    with qtbot.waitSignal(manager.taskFailed, timeout=3000):
        center._cancel_all.click()
    assert handle.cancelled is True


# --- Notifications ---


def test_notify_adds_and_autodismisses(qtbot: QtBot) -> None:
    center = NotificationCenter(default_timeout_ms=50)
    qtbot.addWidget(center)
    center.notify(NotificationLevel.ERROR, "something failed")
    assert center.active_count() == 1
    qtbot.waitUntil(lambda: center.active_count() == 0, timeout=2000)


def test_notify_emits_signal(qtbot: QtBot) -> None:
    center = NotificationCenter(default_timeout_ms=50)
    qtbot.addWidget(center)
    with qtbot.waitSignal(center.notified, timeout=1000) as blocker:
        center.notify(NotificationLevel.WARNING, "heads up")
    assert blocker.args == ["warning", "heads up"]


def test_notify_severity_object_names(qtbot: QtBot) -> None:
    center = NotificationCenter(default_timeout_ms=5000)
    qtbot.addWidget(center)
    toast = center.notify(NotificationLevel.ERROR, "boom")
    assert toast.objectName() == "SeverityError"
