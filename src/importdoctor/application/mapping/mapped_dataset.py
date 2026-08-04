"""A read-only :class:`Dataset` projection that applies a column mapping.

``MappedDatasetView`` presents a source dataset *as if* its columns were the target-system fields:
only mapped target columns are shown, in the template's field order, under the target names. It is a
pure projection over the :class:`Dataset` port (no infrastructure, no copy) — reads delegate to the
source (so staged cell edits and row drops are reflected), so the source is never mutated and the
mapping stays fully reversible until export. Used to write a "prepared for [system]" file whose
headers match the target system.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence

from importdoctor.domain.models.column import ColumnSpec
from importdoctor.domain.models.dataset import Dataset, DatasetChunk
from importdoctor.domain.models.schema import HeaderMapping
from importdoctor.domain.types import CellValue, ColumnRef


class MappedDatasetView:
    """A :class:`Dataset` that projects ``source`` through a :class:`HeaderMapping`.

    ``target_order`` is the template's column names in order; only targets that have a mapped source
    column are exposed (target name -> source name). Implements the full ``Dataset`` protocol.
    """

    def __init__(
        self, source: Dataset, mapping: HeaderMapping, target_order: Sequence[str]
    ) -> None:
        self._source = source
        resolved = {name: mapping.incoming_for(name) for name in target_order}
        self._target_to_source: dict[str, str] = {
            target: incoming for target, incoming in resolved.items() if incoming is not None
        }
        self._targets: tuple[str, ...] = tuple(self._target_to_source)

    def _source_name(self, col: ColumnRef) -> str:
        target = self._targets[col] if isinstance(col, int) else col
        return self._target_to_source[target]

    @property
    def columns(self) -> tuple[ColumnSpec, ...]:
        source_specs = {spec.name: spec for spec in self._source.columns}
        return tuple(
            ColumnSpec(
                name=target,
                index=index,
                inferred_type=source_specs[self._target_to_source[target]].inferred_type,
            )
            for index, target in enumerate(self._targets)
        )

    def n_rows(self) -> int:
        return self._source.n_rows()

    def get(self, row: int, col: ColumnRef) -> CellValue:
        return self._source.get(row, self._source_name(col))

    def set(self, row: int, col: ColumnRef, value: CellValue) -> None:
        self._source.set(row, self._source_name(col), value)

    def iter_column(self, col: ColumnRef) -> Iterator[CellValue]:
        return self._source.iter_column(self._source_name(col))

    def chunks(self, size: int) -> Iterator[DatasetChunk]:
        for chunk in self._source.chunks(size):
            data = {target: chunk.data[self._target_to_source[target]] for target in self._targets}
            yield DatasetChunk(start_row=chunk.start_row, n_rows=chunk.n_rows, data=data)

    def drop_rows(self, rows: Sequence[int]) -> tuple[int, ...]:
        return self._source.drop_rows(rows)

    def restore_rows(self, row_ids: Sequence[int]) -> None:
        self._source.restore_rows(row_ids)
