"""SDK test kit: an in-memory :class:`Dataset` and context for plugin author unit tests.

Dependency-free (no pyarrow), so plugin authors can unit-test rules/fixers without the host's
infrastructure. Mirrors the domain :class:`~importdoctor.domain.models.dataset.Dataset` protocol.
See ``docs/04-plugins/02-plugin-sdk.md`` §11 (SDK test kit).
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field

from importdoctor.domain.models.column import ColumnSpec
from importdoctor.domain.models.dataset import DatasetChunk
from importdoctor.domain.types import CellValue, ColumnRef


class FakeDataset:
    """A simple list-backed :class:`Dataset` for author tests. Edits write to an overlay."""

    def __init__(
        self,
        columns: Sequence[str],
        rows: Sequence[Sequence[CellValue]],
    ) -> None:
        self._names = tuple(columns)
        self._rows = [list(row) for row in rows]

    def _index(self, col: ColumnRef) -> int:
        return col if isinstance(col, int) else self._names.index(col)

    @property
    def columns(self) -> tuple[ColumnSpec, ...]:
        return tuple(ColumnSpec(name=name, index=i) for i, name in enumerate(self._names))

    def n_rows(self) -> int:
        return len(self._rows)

    def get(self, row: int, col: ColumnRef) -> CellValue:
        return self._rows[row][self._index(col)]

    def set(self, row: int, col: ColumnRef, value: CellValue) -> None:
        self._rows[row][self._index(col)] = value

    def iter_column(self, col: ColumnRef) -> Iterator[CellValue]:
        index = self._index(col)
        for row in self._rows:
            yield row[index]

    def chunks(self, size: int) -> Iterator[DatasetChunk]:
        if size <= 0:
            raise ValueError("chunk size must be positive")
        for start in range(0, len(self._rows), size):
            stop = min(start + size, len(self._rows))
            data = {
                name: [self._rows[r][i] for r in range(start, stop)]
                for i, name in enumerate(self._names)
            }
            yield DatasetChunk(start_row=start, n_rows=stop - start, data=data)


@dataclass(frozen=True, slots=True)
class FakeRuleContext:
    """A minimal stand-in for the host's rule context (exposes ``params``)."""

    dataset: FakeDataset
    params: Mapping[str, object] = field(default_factory=dict)
    column_index: int | None = None
