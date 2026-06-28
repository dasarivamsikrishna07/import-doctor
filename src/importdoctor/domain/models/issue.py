"""Severity, location value objects, and the :class:`Issue` value object.

An ``Issue`` is a single detected data-quality problem expressed in plain language; it is
the primary unit streamed from validation to the UI. See
``docs/02-architecture/02-domain-model.md`` §4, §5, §8.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from importdoctor.domain.types import CellValue


class Severity(Enum):
    """Issue urgency, ordered for sorting, filtering, theming, and health scoring."""

    ERROR = "error"
    WARNING = "warning"
    INFO = "info"

    @property
    def rank(self) -> int:
        """Numeric urgency for comparisons: ERROR=2, WARNING=1, INFO=0."""
        return _SEVERITY_RANK[self]


_SEVERITY_RANK: dict[Severity, int] = {
    Severity.ERROR: 2,
    Severity.WARNING: 1,
    Severity.INFO: 0,
}


class LocationScope(Enum):
    """The granularity at which an issue applies."""

    CELL = "cell"
    COLUMN = "column"
    ROW = "row"
    DATASET = "dataset"


@dataclass(frozen=True, slots=True, order=True)
class CellRef:
    """A precise cell coordinate.

    Attributes:
        row: 0-based row index.
        column: Column name (stable across reorders), not a positional index.
    """

    row: int
    column: str

    def __post_init__(self) -> None:
        if self.row < 0:
            raise ValueError(f"CellRef.row must be >= 0, got {self.row}")
        if not self.column:
            raise ValueError("CellRef.column must be a non-empty column name")


@dataclass(frozen=True, slots=True)
class Location:
    """Where an :class:`Issue` applies.

    Field population must match ``scope``:
    CELL -> row & column set; COLUMN -> column only; ROW -> row only; DATASET -> neither.
    """

    scope: LocationScope
    row: int | None = None
    column: str | None = None

    def __post_init__(self) -> None:
        has_row = self.row is not None
        has_col = self.column is not None
        expected = {
            LocationScope.CELL: (True, True),
            LocationScope.COLUMN: (False, True),
            LocationScope.ROW: (True, False),
            LocationScope.DATASET: (False, False),
        }[self.scope]
        if (has_row, has_col) != expected:
            raise ValueError(
                f"Location fields {(has_row, has_col)} do not match scope {self.scope.value}; "
                f"expected (row_set, column_set)={expected}"
            )
        if has_row and self.row is not None and self.row < 0:
            raise ValueError(f"Location.row must be >= 0, got {self.row}")
        if has_col and not self.column:
            raise ValueError("Location.column must be non-empty when set")

    def as_cell_ref(self) -> CellRef | None:
        """Return a :class:`CellRef` iff this is a CELL-scoped location, else ``None``."""
        if self.scope is LocationScope.CELL and self.row is not None and self.column is not None:
            return CellRef(row=self.row, column=self.column)
        return None


@dataclass(frozen=True, slots=True)
class FixSuggestion:
    """A non-binding hint that a fix is available for an issue.

    The actual reversible change is produced by the paired fixer (identified by
    ``fixer_id``); this only advertises availability and an optional preview.
    """

    fixer_id: str
    label: str
    preview_value: CellValue | None = None


@dataclass(frozen=True, slots=True)
class Issue:
    """One detected data-quality problem.

    Attributes:
        rule_id: Identity of the detecting rule (also the pairing key to a fixer).
        severity: ERROR, WARNING, or INFO.
        message: Plain-language description written for non-technical users.
        location: Where the issue applies.
        suggested_fix: Optional available repair.
    """

    rule_id: str
    severity: Severity
    message: str
    location: Location
    suggested_fix: FixSuggestion | None = None

    def __post_init__(self) -> None:
        if not self.rule_id:
            raise ValueError("Issue.rule_id must be non-empty")
        if not self.message:
            raise ValueError("Issue.message must be a non-empty, plain-language description")
