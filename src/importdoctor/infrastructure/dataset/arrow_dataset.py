"""Arrow-backed columnar :class:`Dataset` and its streaming builder/factory.

The canonical in-memory store is a ``pyarrow.Table``. Fixes are applied to a sparse
**staging overlay** (``{(row, col_index): value}``) so the parsed base is never mutated and
the source file is never touched (see ``docs/02-architecture/06-large-file-streaming.md``).

Cell access supports both column name and index (per the domain ``Dataset`` contract).
Rich Arrow values (dates/decimals) are normalized to the domain ``CellValue`` set
(str/number/bool/None) on read; dates/datetimes are returned as ISO strings.

NOTE (deferred): spill-to-disk / memory-mapping for files exceeding the resident budget is
specified in the streaming doc and not yet implemented — this builder accumulates in RAM.
The ``Dataset`` interface is unchanged when spill is added.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence

import pyarrow as pa

from importdoctor.domain.errors import ImportDoctorError
from importdoctor.domain.models.column import ColumnSpec, ColumnType
from importdoctor.domain.models.dataset import DatasetChunk
from importdoctor.domain.types import CellValue, ColumnRef


def _map_arrow_type(arrow_type: pa.DataType) -> ColumnType:
    """Map a pyarrow data type to the domain :class:`ColumnType`."""
    if pa.types.is_boolean(arrow_type):
        return ColumnType.BOOLEAN
    if pa.types.is_integer(arrow_type):
        return ColumnType.INTEGER
    if pa.types.is_floating(arrow_type) or pa.types.is_decimal(arrow_type):
        return ColumnType.FLOAT
    if pa.types.is_date(arrow_type):
        return ColumnType.DATE
    if pa.types.is_timestamp(arrow_type):
        return ColumnType.DATETIME
    if pa.types.is_string(arrow_type) or pa.types.is_large_string(arrow_type):
        return ColumnType.STRING
    return ColumnType.UNKNOWN


def to_cell_value(value: object) -> CellValue:
    """Normalize a Python value from Arrow into the domain ``CellValue`` set."""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    # Dates, datetimes, Decimals, etc. are represented canonically as strings.
    return str(value)


class ArrowDataset:
    """A :class:`Dataset` backed by a ``pyarrow.Table`` with a staging overlay."""

    def __init__(self, table: pa.Table) -> None:
        self._table = table
        self._names: tuple[str, ...] = tuple(table.column_names)
        self._index: dict[str, int] = {name: i for i, name in enumerate(self._names)}
        # Cell overlay is keyed by (stable base-row id, col index) so edits survive drop/restore.
        self._staging: dict[tuple[int, int], CellValue] = {}
        # Row-visibility overlay: stable ids hidden from the read surface (ADR-006).
        self._dropped: set[int] = set()
        self._visible: list[int] = list(range(int(table.num_rows)))

    def _rebuild_visible(self) -> None:
        total = int(self._table.num_rows)
        self._visible = [rid for rid in range(total) if rid not in self._dropped]

    def _stable_id(self, row: int) -> int:
        """Map a visible row index to its stable base-row id."""
        if not 0 <= row < len(self._visible):
            raise ImportDoctorError(f"Row index {row} is out of range")
        return self._visible[row]

    def _col_index(self, col: ColumnRef) -> int:
        if isinstance(col, int):
            if not 0 <= col < len(self._names):
                raise ImportDoctorError(f"Column index {col} is out of range")
            return col
        try:
            return self._index[col]
        except KeyError:
            raise ImportDoctorError(f"Unknown column {col!r}") from None

    @property
    def columns(self) -> tuple[ColumnSpec, ...]:
        return tuple(
            ColumnSpec(name=name, index=i, inferred_type=_map_arrow_type(self._table.field(i).type))
            for i, name in enumerate(self._names)
        )

    def n_rows(self) -> int:
        return len(self._visible)

    def get(self, row: int, col: ColumnRef) -> CellValue:
        col_index = self._col_index(col)
        rid = self._stable_id(row)
        if (rid, col_index) in self._staging:
            return self._staging[rid, col_index]
        return to_cell_value(self._table.column(col_index)[rid].as_py())

    def set(self, row: int, col: ColumnRef, value: CellValue) -> None:
        col_index = self._col_index(col)
        rid = self._stable_id(row)
        self._staging[rid, col_index] = value

    def iter_column(self, col: ColumnRef) -> Iterator[CellValue]:
        col_index = self._col_index(col)
        column = self._table.column(col_index)
        for rid in self._visible:
            if (rid, col_index) in self._staging:
                yield self._staging[rid, col_index]
            else:
                yield to_cell_value(column[rid].as_py())

    def chunks(self, size: int) -> Iterator[DatasetChunk]:
        if size <= 0:
            raise ValueError("chunk size must be positive")
        visible = self._visible
        for start in range(0, len(visible), size):
            ids = visible[start : start + size]
            data: dict[str, list[CellValue]] = {}
            for col_index, name in enumerate(self._names):
                column = self._table.column(col_index)
                values: list[CellValue] = []
                for rid in ids:
                    if (rid, col_index) in self._staging:
                        values.append(self._staging[rid, col_index])
                    else:
                        values.append(to_cell_value(column[rid].as_py()))
                data[name] = values
            yield DatasetChunk(start_row=start, n_rows=len(ids), data=data)

    def drop_rows(self, rows: Sequence[int]) -> tuple[int, ...]:
        ids = sorted({self._stable_id(row) for row in rows})
        self._dropped.update(ids)
        self._rebuild_visible()
        return tuple(ids)

    def restore_rows(self, row_ids: Sequence[int]) -> None:
        self._dropped.difference_update(row_ids)
        self._rebuild_visible()


class ArrowDatasetBuilder:
    """A :class:`DatasetSink` that accumulates streamed chunks into an :class:`ArrowDataset`.

    Each chunk is converted to Arrow immediately and only the Arrow arrays are retained, so
    peak memory tracks Arrow's compact layout rather than the Python objects that carried the
    values in (rule 12). Holding whole columns as Python lists until ``finish`` cost ~5x the
    file size on a 167MB import; converting per chunk keeps that bounded.

    Types are unified at ``finish``: chunks that disagree widen to text (see :func:`_to_array`).
    """

    def __init__(self) -> None:
        self._names: list[str] = []
        self._chunks: dict[str, list[pa.Array]] = {}

    def begin(self, columns: Sequence[ColumnSpec]) -> None:
        self._names = [spec.name for spec in columns]
        self._chunks = {name: [] for name in self._names}

    def append_chunk(self, chunk: DatasetChunk) -> None:
        for name in self._names:
            self._chunks[name].append(_to_array(list(chunk.data[name])))

    def finish(self) -> ArrowDataset:
        if not self._names:
            return ArrowDataset(pa.table({}))
        table = pa.table({name: _combine(self._chunks[name]) for name in self._names})
        return ArrowDataset(table)


def _combine(arrays: list[pa.Array]) -> pa.ChunkedArray:
    """Join one column's per-chunk arrays, widening to text if the chunks disagree on type.

    A parser that recovers mid-file (the CSV pandas fallback) emits text for rows the fast
    path typed as numbers, so the chunks of a single column can differ. Text is the only type
    that can hold both, and preserving the values matters more than the narrower type.
    """
    if not arrays:
        return pa.chunked_array([pa.array([])])
    types = {array.type for array in arrays}
    if len(types) > 1:
        arrays = [
            array if array.type == pa.string() else array.cast(pa.string()) for array in arrays
        ]
    return pa.chunked_array(arrays)


def _to_array(values: list[CellValue]) -> pa.Array:
    """Build a column, widening to text when one column carries mixed types.

    A column can receive values of more than one type when a parser recovers mid-file — the
    CSV reader's pandas fallback delivers text where the fast pyarrow path delivered numbers.
    Refusing to build the table there would throw the user's data away over an inconsistency
    the product exists to surface, so widen to text and let the rules report it.
    """
    try:
        return pa.array(values)
    except (pa.ArrowInvalid, pa.ArrowTypeError):
        return pa.array([None if v is None else str(v) for v in values], type=pa.string())


class ArrowDatasetFactory:
    """A :class:`DatasetFactory` producing :class:`ArrowDatasetBuilder` sinks."""

    def new_sink(self) -> ArrowDatasetBuilder:
        return ArrowDatasetBuilder()
