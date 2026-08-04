"""Tests for MappedDatasetView (read-only column projection)."""

from __future__ import annotations

from importdoctor.application.mapping.mapped_dataset import MappedDatasetView
from importdoctor.domain.models.dataset import Dataset
from importdoctor.domain.models.schema import HeaderMapping
from tests.fakes.fake_dataset import FakeDataset


def _source() -> FakeDataset:
    return FakeDataset(
        ["E-Mail", "First", "Junk"],
        [["a@b.com", "Al", "x"], ["c@d.com", "Bo", "y"]],
    )


def _mapping() -> HeaderMapping:
    # target -> source: Email<-E-Mail, First Name<-First ; "Junk" unused; "Phone" target unmapped
    return HeaderMapping(
        schema_id="hubspot.contacts",
        pairs=(("E-Mail", "Email"), ("First", "First Name")),
        unmapped_incoming=("Junk",),
        unmapped_schema=("Phone",),
    )


def _view() -> MappedDatasetView:
    return MappedDatasetView(_source(), _mapping(), ["Email", "First Name", "Phone"])


def test_is_a_dataset() -> None:
    assert isinstance(_view(), Dataset)


def test_columns_are_target_names_in_order_only_mapped() -> None:
    view = _view()
    assert [c.name for c in view.columns] == ["Email", "First Name"]  # Phone excluded (unmapped)


def test_reads_delegate_to_source_by_target_name() -> None:
    view = _view()
    assert view.n_rows() == 2
    assert view.get(0, "Email") == "a@b.com"
    assert view.get(1, "First Name") == "Bo"
    assert list(view.iter_column("Email")) == ["a@b.com", "c@d.com"]


def test_chunks_relabel_to_target_names() -> None:
    chunks = list(_view().chunks(1))  # exhaust the generator (2 rows -> 2 chunks)
    assert len(chunks) == 2
    assert set(chunks[0].data) == {"Email", "First Name"}
    assert chunks[0].data["Email"] == ["a@b.com"]
    assert chunks[1].data["Email"] == ["c@d.com"]


def test_set_delegates_to_source_and_does_not_touch_unmapped() -> None:
    source = _source()
    view = MappedDatasetView(source, _mapping(), ["Email", "First Name", "Phone"])
    view.set(0, "Email", "z@z.com")
    assert source.get(0, "E-Mail") == "z@z.com"  # written to the source column
    assert source.get(0, "Junk") == "x"  # unmapped source column untouched


def test_drop_rows_delegates() -> None:
    source = _source()
    view = MappedDatasetView(source, _mapping(), ["Email", "First Name", "Phone"])
    ids = view.drop_rows([0])
    assert view.n_rows() == 1
    assert view.get(0, "Email") == "c@d.com"
    view.restore_rows(ids)
    assert view.n_rows() == 2
