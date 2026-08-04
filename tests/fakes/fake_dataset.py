"""An in-memory, deterministic :class:`Dataset` for pure domain tests.

Columnar dict-backed; implements the full ``Dataset`` protocol so tests can exercise
fix commands and rules without the Arrow infrastructure adapter.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence

from importdoctor.domain.models.column import ColumnSpec, ColumnType
from importdoctor.domain.models.dataset import DatasetChunk
from importdoctor.domain.types import CellValue, ColumnRef


class FakeDataset:
    """A simple in-memory dataset backed by ``{column_name: [values]}``.

    Supports both name- and index-based column access (per the domain ``Dataset`` contract).
    """

    def __init__(self, columns: Sequence[str], rows: Sequence[Sequence[CellValue]]) -> None:
        self._column_names = tuple(columns)
        self._data: dict[str, list[CellValue]] = {name: [] for name in self._column_names}
        for row in rows:
            if len(row) != len(self._column_names):
                raise ValueError("row width does not match number of columns")
            for name, value in zip(self._column_names, row, strict=True):
                self._data[name].append(value)
        # Row-visibility overlay (ADR-006): stable ids are original row positions.
        self._base_rows = len(rows)
        self._dropped: set[int] = set()
        self._visible: list[int] = list(range(self._base_rows))

    def _name(self, col: ColumnRef) -> str:
        return self._column_names[col] if isinstance(col, int) else col

    def _stable_id(self, row: int) -> int:
        return self._visible[row]

    def _rebuild_visible(self) -> None:
        self._visible = [rid for rid in range(self._base_rows) if rid not in self._dropped]

    @property
    def columns(self) -> tuple[ColumnSpec, ...]:
        return tuple(
            ColumnSpec(name=name, index=i, inferred_type=ColumnType.UNKNOWN)
            for i, name in enumerate(self._column_names)
        )

    def n_rows(self) -> int:
        return len(self._visible)

    def get(self, row: int, col: ColumnRef) -> CellValue:
        return self._data[self._name(col)][self._stable_id(row)]

    def set(self, row: int, col: ColumnRef, value: CellValue) -> None:
        self._data[self._name(col)][self._stable_id(row)] = value

    def iter_column(self, col: ColumnRef) -> Iterator[CellValue]:
        values = self._data[self._name(col)]
        for rid in self._visible:
            yield values[rid]

    def chunks(self, size: int) -> Iterator[DatasetChunk]:
        if size <= 0:
            raise ValueError("chunk size must be positive")
        for start in range(0, len(self._visible), size):
            ids = self._visible[start : start + size]
            window = {name: [self._data[name][rid] for rid in ids] for name in self._column_names}
            yield DatasetChunk(start_row=start, n_rows=len(ids), data=window)

    def drop_rows(self, rows: Sequence[int]) -> tuple[int, ...]:
        ids = sorted({self._stable_id(row) for row in rows})
        self._dropped.update(ids)
        self._rebuild_visible()
        return tuple(ids)

    def restore_rows(self, row_ids: Sequence[int]) -> None:
        self._dropped.difference_update(row_ids)
        self._rebuild_visible()
