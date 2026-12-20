"""Tests for the Arrow-backed Dataset, builder, and factory."""

from __future__ import annotations

from collections.abc import Callable

import pyarrow as pa
import pytest

from importdoctor.domain.errors import ImportDoctorError
from importdoctor.domain.models.column import ColumnSpec, ColumnType
from importdoctor.domain.models.dataset import Dataset, DatasetChunk
from importdoctor.infrastructure.dataset.arrow_dataset import (
    ArrowDataset,
    ArrowDatasetFactory,
)


def _dataset() -> ArrowDataset:
    return ArrowDataset(pa.table({"name": ["a", "b", "c"], "age": [1, 2, 3]}))


def test_satisfies_dataset_protocol() -> None:
    assert isinstance(_dataset(), Dataset)


def test_drop_rows_compacts_visible_view() -> None:
    ds = _dataset()  # rows a/b/c
    ids = ds.drop_rows([1])  # hide the middle (visible) row
    assert ds.n_rows() == 2
    assert [ds.get(r, "name") for r in range(2)] == ["a", "c"]
    assert list(ds.iter_column("name")) == ["a", "c"]
    chunk = next(ds.chunks(10))
    assert chunk.n_rows == 2
    assert chunk.data["name"] == ["a", "c"]
    # restore returns the exact prior view
    ds.restore_rows(ids)
    assert ds.n_rows() == 3
    assert [ds.get(r, "name") for r in range(3)] == ["a", "b", "c"]


def test_drop_rows_returns_stable_ids_and_is_deterministic() -> None:
    ds = _dataset()
    # dropping visible rows 0 and 2 → stable ids 0 and 2, sorted
    assert ds.drop_rows([2, 0]) == (0, 2)
    assert ds.n_rows() == 1
    assert ds.get(0, "name") == "b"


def test_edit_survives_drop_and_restore() -> None:
    ds = _dataset()
    ds.set(2, "name", "C!")  # edit visible row 2 (stable id 2)
    ids = ds.drop_rows([0])  # hide row a; "C!" is now at visible index 1
    assert ds.get(1, "name") == "C!"
    ds.restore_rows(ids)
    assert ds.get(2, "name") == "C!"  # edit preserved across drop/restore


def test_drop_out_of_range_raises() -> None:
    ds = _dataset()
    with pytest.raises(ImportDoctorError):
        ds.drop_rows([5])


def test_columns_and_inferred_types() -> None:
    columns = _dataset().columns
    assert [c.name for c in columns] == ["name", "age"]
    assert columns[0].inferred_type is ColumnType.STRING
    assert columns[1].inferred_type is ColumnType.INTEGER


def test_n_rows() -> None:
    assert _dataset().n_rows() == 3


def test_get_by_name_and_index_agree() -> None:
    ds = _dataset()
    assert ds.get(0, "name") == ds.get(0, 0) == "a"
    assert ds.get(2, "age") == ds.get(2, 1) == 3


def test_set_writes_to_staging_overlay() -> None:
    ds = _dataset()
    ds.set(0, "name", "Z")
    assert ds.get(0, "name") == "Z"
    assert ds.get(0, 0) == "Z"


def test_iter_column_applies_overlay() -> None:
    ds = _dataset()
    ds.set(1, "age", 99)
    assert list(ds.iter_column("age")) == [1, 99, 3]


def test_chunks_partition_in_order() -> None:
    ds = ArrowDataset(pa.table({"n": list(range(10))}))
    chunks = list(ds.chunks(4))
    assert [c.start_row for c in chunks] == [0, 4, 8]
    assert [c.n_rows for c in chunks] == [4, 4, 2]
    assert [v for c in chunks for v in c.data["n"]] == list(range(10))


def test_chunks_reflect_staging() -> None:
    ds = _dataset()
    ds.set(0, "name", "Z")
    first = next(ds.chunks(10))
    assert first.data["name"][0] == "Z"


def test_chunks_rejects_nonpositive_size() -> None:
    with pytest.raises(ValueError, match="positive"):
        next(_dataset().chunks(0))


@pytest.mark.parametrize(
    "access",
    [lambda ds: ds.get(99, "name"), lambda ds: ds.get(0, "missing"), lambda ds: ds.get(0, 5)],
)
def test_out_of_range_access_raises(access: Callable[[ArrowDataset], object]) -> None:
    with pytest.raises(ImportDoctorError):
        access(_dataset())


def test_builder_roundtrip_across_chunks() -> None:
    sink = ArrowDatasetFactory().new_sink()
    sink.begin([ColumnSpec("a", 0), ColumnSpec("b", 1)])
    sink.append_chunk(DatasetChunk(0, 2, {"a": [1, 2], "b": ["x", "y"]}))
    sink.append_chunk(DatasetChunk(2, 1, {"a": [3], "b": ["z"]}))
    ds = sink.finish()
    assert isinstance(ds, Dataset)
    assert ds.n_rows() == 3
    assert ds.get(2, "b") == "z"
    assert ds.get(0, "a") == 1


def test_empty_builder_yields_empty_dataset() -> None:
    sink = ArrowDatasetFactory().new_sink()
    sink.begin([])
    ds = sink.finish()
    assert ds.n_rows() == 0
    assert ds.columns == ()


def test_arrow_type_mapping_across_types() -> None:
    import datetime
    from decimal import Decimal

    table = pa.table(
        {
            "flag": pa.array([True, False]),
            "ratio": pa.array([1.5, 2.5]),
            "amount": pa.array([Decimal("1.00"), Decimal("2.00")], type=pa.decimal128(5, 2)),
            "day": pa.array([datetime.date(2026, 1, 1), datetime.date(2026, 1, 2)]),
            "ts": pa.array(
                [datetime.datetime(2026, 1, 1, 9, 0), datetime.datetime(2026, 1, 2, 9, 0)]
            ),
            "tags": pa.array([[1, 2], [3]], type=pa.list_(pa.int64())),
        }
    )
    types = {c.name: c.inferred_type for c in ArrowDataset(table).columns}
    assert types["flag"] is ColumnType.BOOLEAN
    assert types["ratio"] is ColumnType.FLOAT
    assert types["amount"] is ColumnType.FLOAT
    assert types["day"] is ColumnType.DATE
    assert types["ts"] is ColumnType.DATETIME
    assert types["tags"] is ColumnType.UNKNOWN


def test_rich_values_normalized_to_strings() -> None:
    import datetime

    ds = ArrowDataset(pa.table({"day": pa.array([datetime.date(2026, 1, 1)])}))
    assert ds.get(0, "day") == "2026-01-01"


def test_builder_widens_column_when_chunks_disagree_on_type() -> None:
    """A parser that recovers mid-file emits text where earlier chunks held numbers.

    Text is the only type that holds both, and keeping the values matters more than the
    narrower type — refusing to build the table would discard the user's data.
    """
    sink = ArrowDatasetFactory().new_sink()
    sink.begin([ColumnSpec(name="a", index=0)])
    sink.append_chunk(DatasetChunk(start_row=0, n_rows=1, data={"a": [1]}))
    sink.append_chunk(DatasetChunk(start_row=1, n_rows=1, data={"a": ["x"]}))

    dataset = sink.finish()

    assert dataset.n_rows() == 2
    assert dataset.get(0, "a") == "1"
    assert dataset.get(1, "a") == "x"


def test_builder_widens_mixed_types_inside_one_chunk() -> None:
    sink = ArrowDatasetFactory().new_sink()
    sink.begin([ColumnSpec(name="a", index=0)])
    sink.append_chunk(DatasetChunk(start_row=0, n_rows=2, data={"a": [1, "x"]}))

    dataset = sink.finish()

    assert dataset.get(0, "a") == "1"
    assert dataset.get(1, "a") == "x"


def test_builder_with_columns_but_no_chunks_is_empty() -> None:
    sink = ArrowDatasetFactory().new_sink()
    sink.begin([ColumnSpec(name="a", index=0)])

    dataset = sink.finish()

    assert dataset.n_rows() == 0
    assert [c.name for c in dataset.columns] == ["a"]
