"""Duplicate-detection output and configuration types (richer doc-03 model).

Canonical per ``docs/03-engine/03-duplicate-detection.md`` §2, §7 (reconciliation #8 — see
``docs/RECONCILIATIONS.md``). Pure data: stdlib only.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Literal


class MatchKind(Enum):
    """How a duplicate group was formed."""

    EXACT = "exact"
    FUZZY = "fuzzy"


class RepresentativeStrategy(Enum):
    """How the surviving (representative) row of a group is chosen (deterministic)."""

    FIRST = "first"
    LAST = "last"
    MOST_COMPLETE = "most_complete"
    LONGEST = "longest"


@dataclass(frozen=True, slots=True)
class NormalizationOptions:
    """Match-time normalization applied to key columns (never alters staged data)."""

    trim: bool = True
    collapse_ws: bool = True
    casefold: bool = True
    strip_accents: bool = False
    strip_punct: bool = False
    unicode_form: Literal["NFC", "NFD", "NFKC", "NFKD"] = "NFC"
    type_aware: bool = True


@dataclass(frozen=True, slots=True)
class DuplicateMember:
    """One row in a duplicate group."""

    row_index: int
    similarity_to_rep: float  # 1.0 for the exact tier

    def __post_init__(self) -> None:
        if self.row_index < 0:
            raise ValueError("DuplicateMember.row_index must be >= 0")
        if not 0.0 <= self.similarity_to_rep <= 1.0:
            raise ValueError("DuplicateMember.similarity_to_rep must be in [0, 1]")


@dataclass(frozen=True, slots=True)
class DuplicateGroup:
    """A set of rows considered duplicates of one another.

    Attributes:
        group_id: Deterministic id (hash of the sorted member row indices).
        kind: EXACT or FUZZY.
        key_columns: Columns that formed the match key.
        representative: The chosen survivor row index (a member).
        members: All members, sorted by ``row_index`` (at least two).
        confidence: Group-level confidence; ``1.0`` for EXACT.
        rule_id: The detecting rule id (e.g. ``uniqueness.duplicate_key``).
    """

    group_id: str
    kind: MatchKind
    key_columns: tuple[str, ...]
    representative: int
    members: tuple[DuplicateMember, ...]
    confidence: float
    rule_id: str

    def __post_init__(self) -> None:
        if len(self.members) < 2:
            raise ValueError("DuplicateGroup must have at least two members")
        rows = [m.row_index for m in self.members]
        if rows != sorted(rows):
            raise ValueError("DuplicateGroup.members must be sorted by row_index")
        if self.representative not in rows:
            raise ValueError("DuplicateGroup.representative must be one of the members")
        if not 0.0 < self.confidence <= 1.0:
            raise ValueError("DuplicateGroup.confidence must be in (0, 1]")
        if self.kind is MatchKind.EXACT and self.confidence != 1.0:
            raise ValueError("EXACT duplicate groups must have confidence 1.0")

    @property
    def member_rows(self) -> tuple[int, ...]:
        """The member row indices (convenience accessor)."""
        return tuple(m.row_index for m in self.members)
