"""Linear undo/redo stack over a dataset's staging overlay.

Implements the two-stack model from ``docs/03-engine/07-undo-redo.md`` §3-§6: commit applies
a command and clears redo; undo reverts and moves to redo; redo re-applies. A "saved marker"
drives the dirty indicator.
"""

from __future__ import annotations

from importdoctor.domain.models.dataset import Dataset
from importdoctor.domain.models.fix import FixCommand


class CommandStack:
    """Owns the undo/redo stacks for one document/dataset."""

    def __init__(self, dataset: Dataset) -> None:
        self._dataset = dataset
        self._undo: list[FixCommand] = []
        self._redo: list[FixCommand] = []
        self._saved_marker = 0

    def commit(self, command: FixCommand) -> None:
        """Apply ``command``, record it, and invalidate the redo branch."""
        command.apply(self._dataset)
        self._undo.append(command)
        self._redo.clear()

    def seed(self, command: FixCommand) -> None:
        """Record an already-applied command WITHOUT re-applying it.

        Used to rehydrate history after a session restore (the edits are already on the staging
        overlay); undo then reverts them and re-save preserves them. Clears the redo branch.
        """
        self._undo.append(command)
        self._redo.clear()

    def applied(self) -> tuple[FixCommand, ...]:
        """The commands currently applied (undo stack), oldest first."""
        return tuple(self._undo)

    def undo(self) -> FixCommand | None:
        if not self._undo:
            return None
        command = self._undo.pop()
        command.revert(self._dataset)
        self._redo.append(command)
        return command

    def redo(self) -> FixCommand | None:
        if not self._redo:
            return None
        command = self._redo.pop()
        command.apply(self._dataset)
        self._undo.append(command)
        return command

    def jump_to(self, index: int) -> None:
        """Move the history pointer so exactly ``index`` commands are applied."""
        if index < 0:
            raise ValueError("history index must be >= 0")
        while len(self._undo) > index:
            self.undo()
        while len(self._undo) < index and self._redo:
            self.redo()

    def can_undo(self) -> bool:
        return bool(self._undo)

    def can_redo(self) -> bool:
        return bool(self._redo)

    def depth(self) -> int:
        return len(self._undo)

    def labels(self) -> tuple[str, ...]:
        """Labels of applied commands, oldest first."""
        return tuple(command.label for command in self._undo)

    def mark_saved(self) -> None:
        self._saved_marker = len(self._undo)

    def is_dirty(self) -> bool:
        return len(self._undo) != self._saved_marker
