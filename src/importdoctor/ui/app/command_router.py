"""``CommandRegistry``: a central registry/dispatch for named commands (Module 31).

Every user-invokable action registers here as a :class:`Command`; the command palette and the
shortcut system both drive commands through this registry, so there is one source of truth for
"what the app can do". See ``docs/05-ui-ux/07-command-palette.md``.
"""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal

from importdoctor.ui.app.shortcuts import Command


class CommandRegistry(QObject):
    """Holds registered commands and dispatches them by id."""

    commandRun = Signal(str)  # command id, after the handler runs

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._commands: dict[str, Command] = {}

    def register(self, command: Command) -> None:
        """Register (or replace) a command by id."""
        self._commands[command.command_id] = command

    def all_commands(self) -> tuple[Command, ...]:
        """All commands, ordered by label for stable palette display."""
        return tuple(sorted(self._commands.values(), key=lambda c: c.label.lower()))

    def get(self, command_id: str) -> Command | None:
        """The command for ``command_id``, or ``None``."""
        return self._commands.get(command_id)

    def run(self, command_id: str) -> bool:
        """Invoke a command's handler; returns True if it was found and run."""
        command = self._commands.get(command_id)
        if command is None:
            return False
        command.handler()
        self.commandRun.emit(command_id)
        return True
