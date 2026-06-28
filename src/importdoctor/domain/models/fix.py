"""Reversible fixes: :class:`FixType`, :class:`CellEdit`, :class:`Changeset`, and the
:class:`FixCommand` protocol (Command pattern).

A fix is a reversible command; a bulk fix is a single command wrapping many edits so it is
one undoable transaction. Commands mutate only the in-memory staging layer — the source
file is never touched. See ``docs/02-architecture/02-domain-model.md`` §9, §10 and
``docs/03-engine/06-fix-engine.md``.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Protocol, runtime_checkable

from importdoctor.domain.models.dataset import Dataset
from importdoctor.domain.models.issue import CellRef
from importdoctor.domain.types import CellValue


class FixType(Enum):
    """The kind of change an edit represents; drives diff color-coding and change-logs."""

    EDIT = "edit"
    FILL = "fill"
    CLEAR = "clear"
    TRIM = "trim"
    REFORMAT = "reformat"
    DEDUPE = "dedupe"
    REPLACE = "replace"


@dataclass(frozen=True, slots=True)
class CellEdit:
    """The atomic, reversible unit of change recorded by a :class:`FixCommand`."""

    ref: CellRef
    old_value: CellValue
    new_value: CellValue
    fix_type: FixType


@dataclass(frozen=True, slots=True)
class Changeset:
    """A structured, value-level before/after description.

    The diff viewer renders this; it is not a text diff. Within a single changeset there
    is at most one edit per cell, and edits are ordered deterministically by
    ``(row, column)``.
    """

    edits: tuple[CellEdit, ...]

    def __post_init__(self) -> None:
        refs = [e.ref for e in self.edits]
        if len(refs) != len(set(refs)):
            raise ValueError("Changeset must contain at most one edit per cell")
        ordered = tuple(sorted(self.edits, key=lambda e: (e.ref.row, e.ref.column)))
        if ordered != self.edits:
            raise ValueError("Changeset edits must be ordered by (row, column)")

    def affected_rows(self) -> int:
        """Count of distinct rows touched by this changeset."""
        return len({edit.ref.row for edit in self.edits})

    def by_type(self) -> dict[FixType, int]:
        """Edit counts grouped by :class:`FixType`, for the change-log summary."""
        counts: dict[FixType, int] = {}
        for edit in self.edits:
            counts[edit.fix_type] = counts.get(edit.fix_type, 0) + 1
        return counts


@runtime_checkable
class FixCommand(Protocol):
    """A reversible change to a :class:`Dataset` (Command pattern).

    Invariants (covered by tests on concrete commands): ``apply`` then ``revert`` returns
    the dataset to its exact prior state; ``targets`` equals the set of refs in
    ``to_changeset()``; commands are deterministic and operate on staging only.
    """

    @property
    def label(self) -> str:
        """Plain-language action name shown in the Action History panel."""
        ...

    @property
    def targets(self) -> tuple[CellRef, ...]:
        """The cells this command affects (for preview / affected-count)."""
        ...

    def apply(self, dataset: Dataset) -> None:
        """Apply all edits to the dataset's staging layer (reversibly)."""
        ...

    def revert(self, dataset: Dataset) -> None:
        """Restore the prior state exactly (old value for each edit)."""
        ...

    def to_changeset(self) -> Changeset:
        """Describe this command as a structured changeset for the diff viewer."""
        ...
