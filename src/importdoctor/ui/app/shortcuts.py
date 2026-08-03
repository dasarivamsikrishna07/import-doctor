"""``ShortcutManager``: named commands with remappable, persisted key bindings (Module 30).

Commands are registered by id with a default key sequence; the user may override bindings, which
persist via the ``ConfigStore`` (``shortcuts/overrides`` JSON map). The manager installs
``QShortcut``s on a host widget and re-installs them when bindings change. See
``docs/05-ui-ux/04-keyboard-shortcuts.md``.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import QObject
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QWidget

from importdoctor.domain.ports import ConfigStore

_OVERRIDES_KEY = "shortcuts/overrides"


@dataclass(frozen=True)
class Command:
    """A bindable command: stable id, label, default key sequence, and handler."""

    command_id: str
    label: str
    default_sequence: str
    handler: Callable[[], None]


class ShortcutManager(QObject):
    """Registers commands and installs their (possibly overridden) shortcuts on a host widget."""

    def __init__(
        self, host: QWidget, config: ConfigStore | None = None, parent: QObject | None = None
    ) -> None:
        super().__init__(parent)
        self._host = host
        self._config = config
        self._commands: dict[str, Command] = {}
        self._shortcuts: dict[str, QShortcut] = {}

    def register(self, command: Command) -> None:
        """Register a command and install its shortcut (honoring any saved override)."""
        self._commands[command.command_id] = command
        self._install(command)

    def binding(self, command_id: str) -> str:
        """The effective key sequence for a command (override if set, else the default)."""
        overrides = self._overrides()
        if command_id in overrides:
            return overrides[command_id]
        return self._commands[command_id].default_sequence

    def rebind(self, command_id: str, sequence: str) -> None:
        """Override a command's key sequence, persist it, and re-install the shortcut.

        Raises:
            KeyError: If ``command_id`` is not registered.
        """
        if command_id not in self._commands:
            raise KeyError(command_id)
        overrides = self._overrides()
        overrides[command_id] = sequence
        if self._config is not None:
            self._config.set(_OVERRIDES_KEY, overrides)
        self._install(self._commands[command_id])

    def commands(self) -> tuple[Command, ...]:
        """All registered commands, ordered by id."""
        return tuple(self._commands[cid] for cid in sorted(self._commands))

    def _overrides(self) -> dict[str, str]:
        if self._config is None:
            return {}
        raw = self._config.get_json(_OVERRIDES_KEY, {})
        if not isinstance(raw, dict):
            return {}
        return {str(k): str(v) for k, v in raw.items()}

    def _install(self, command: Command) -> None:
        existing = self._shortcuts.pop(command.command_id, None)
        if existing is not None:
            existing.setParent(None)
            existing.deleteLater()
        shortcut = QShortcut(QKeySequence(self.binding(command.command_id)), self._host)
        shortcut.activated.connect(command.handler)
        self._shortcuts[command.command_id] = shortcut
