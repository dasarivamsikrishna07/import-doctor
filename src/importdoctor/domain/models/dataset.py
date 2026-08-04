"""The :class:`Dataset` protocol — the central tabular abstraction.

Rules, fixers, the schema validator, and exporters all work against this Protocol so the
core never depends on the concrete (Arrow-backed) backing store. The implementation lives
in ``infrastructure/dataset/``. See ``docs/02-architecture/02-domain-model.md`` §6.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from importdoctor.domain.models.column import ColumnSpec
from importdoctor.domain.types import CellValue, ColumnRef


@dataclass(frozen=True, slots=True)
class DatasetChunk:
    """A contiguous row-window of a :class:`Dataset`.

    Attributes:
        start_row: Absolute index of this window's first row within the dataset.
        n_rows: Number of rows in this window.
        data: Column-name -> values for this window; order matches ``Dataset.columns``.
    """

    start_row: int
    n_rows: int
    data: Mapping[str, Sequence[CellValue]]


@runtime_checkable
class Dataset(Protocol):
    """A streaming tabular store that hides its backing implementation.

    Implementations must be safe to read from a worker thread; mutation via :meth:`set`
    is performed only by fix commands and serialized by the application layer.
    ``chunks()`` must stream — it must not require loading the whole dataset into memory.
    """

    @property
    def columns(self) -> tuple[ColumnSpec, ...]:
        """Ordered column specs; stable identity is the column name."""
        ...

    def n_rows(self) -> int:
        """Total row count (the count parsed so far for an in-progress import)."""
        ...

    def get(self, row: int, col: ColumnRef) -> CellValue:
        """Read one cell by row index and column reference (name or index).

        Raises:
            ImportDoctorError: On out-of-range access (domain-wrapped).
        """
        ...

    def set(self, row: int, col: ColumnRef, value: CellValue) -> None:
        """Write one cell into the in-memory staging layer only.

        ``col`` may be a column name or index. The original source file is never
        mutated. Invoked solely by ``FixCommand``.
        """
        ...

    def iter_column(self, col: ColumnRef) -> Iterator[CellValue]:
        """Stream a single column's values top to bottom (by name or index)."""
        ...

    def chunks(self, size: int) -> Iterator[DatasetChunk]:
        """Yield ordered, non-overlapping row-windows of ``size`` rows."""
        ...

    def drop_rows(self, rows: Sequence[int]) -> tuple[int, ...]:
        """Hide the given **visible** rows from all reads/iteration (staging only).

        Reversible and source-safe: the parsed base and the user's file are never mutated.
        Returns opaque, stable row ids that :meth:`restore_rows` can later un-hide (a hidden
        row has no visible index, so restore is by id). Invoked solely by a ``FixCommand``.
        See ``docs/09-adr/ADR-006-reversible-row-removal.md``.
        """
        ...

    def restore_rows(self, row_ids: Sequence[int]) -> None:
        """Un-hide rows previously hidden, by the ids returned from :meth:`drop_rows`."""
        ...
