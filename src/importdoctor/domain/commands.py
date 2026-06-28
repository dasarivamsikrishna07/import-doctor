"""Concrete reversible commands (Command pattern).

``EditCommand`` wraps a set of :class:`CellEdit`s; ``Transaction`` groups commands into one
undoable step. Both implement the :class:`FixCommand` protocol and operate only on a
:class:`Dataset`'s staging overlay (the source file is never touched). See
``docs/03-engine/07-undo-redo.md`` §2 and ``docs/03-engine/06-fix-engine.md`` §8.

``apply`` then ``revert`` is an exact inverse; ``revert`` iterates in reverse so stacked edits
to the same cell unwind correctly.
"""

from __future__ import annotations

from dataclasses import dataclass

from importdoctor.domain.models.dataset import Dataset
from importdoctor.domain.models.fix import CellEdit, Changeset, FixCommand
from importdoctor.domain.models.issue import CellRef


def _merge_changeset(edits: tuple[CellEdit, ...]) -> Changeset:
    """Dedupe to last-writer-per-cell and order by ``(row, column)`` for a valid Changeset."""
    by_ref: dict[CellRef, CellEdit] = {}
    for edit in edits:
        by_ref[edit.ref] = edit
    ordered = tuple(sorted(by_ref.values(), key=lambda e: (e.ref.row, e.ref.column)))
    return Changeset(edits=ordered)


@dataclass(slots=True)
class EditCommand:
    """A reversible command applying a set of cell edits."""

    label: str
    edits: tuple[CellEdit, ...]
    rule_id: str | None = None

    @property
    def targets(self) -> tuple[CellRef, ...]:
        return tuple(edit.ref for edit in self.edits)

    def cell_count(self) -> int:
        return len(self.edits)

    def apply(self, dataset: Dataset) -> None:
        for edit in self.edits:
            dataset.set(edit.ref.row, edit.ref.column, edit.new_value)

    def revert(self, dataset: Dataset) -> None:
        for edit in reversed(self.edits):
            dataset.set(edit.ref.row, edit.ref.column, edit.old_value)

    def to_changeset(self) -> Changeset:
        return _merge_changeset(self.edits)


@dataclass(slots=True)
class Transaction:
    """A group of commands treated as one undoable step (e.g. one bulk fix or Fix All)."""

    label: str
    children: tuple[FixCommand, ...]

    @property
    def targets(self) -> tuple[CellRef, ...]:
        return tuple(target for child in self.children for target in child.targets)

    def cell_count(self) -> int:
        return len(set(self.targets))

    def apply(self, dataset: Dataset) -> None:
        for child in self.children:
            child.apply(dataset)

    def revert(self, dataset: Dataset) -> None:
        for child in reversed(self.children):
            child.revert(dataset)

    def to_changeset(self) -> Changeset:
        merged = tuple(edit for child in self.children for edit in child.to_changeset().edits)
        return _merge_changeset(merged)
