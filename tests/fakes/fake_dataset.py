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
        self._n_rows = len(rows)
        self._data: dict[str, list[CellValue]] = {name: [] for name in self._column_names}
        for row in rows:
            if len(row) != len(self._column_names):
                raise ValueError("row width does not match number of columns")
            for name, value in zip(self._column_names, row, strict=True):
                self._data[name].append(value)

    def _name(self, col: ColumnRef) -> str:
        return self._column_names[col] if isinstance(col, int) else col

    @property
    def columns(self) -> tuple[ColumnSpec, ...]:
        return tuple(
            ColumnSpec(name=name, index=i, inferred_type=ColumnType.UNKNOWN)
            for i, name in enumerate(self._column_names)
        )

    def n_rows(self) -> int:
        return self._n_rows

    def get(self, row: int, col: ColumnRef) -> CellValue:
        return self._data[self._name(col)][row]

    def set(self, row: int, col: ColumnRef, value: CellValue) -> None:
        self._data[self._name(col)][row] = value

    def iter_column(self, col: ColumnRef) -> Iterator[CellValue]:
        yield from self._data[self._name(col)]

    def chunks(self, size: int) -> Iterator[DatasetChunk]:
        if size <= 0:
            raise ValueError("chunk size must be positive")
        for start in range(0, self._n_rows, size):
            stop = min(start + size, self._n_rows)
            window = {name: self._data[name][start:stop] for name in self._column_names}
            yield DatasetChunk(start_row=start, n_rows=stop - start, data=window)
