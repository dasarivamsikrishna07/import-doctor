"""Tests that concrete objects satisfy the domain protocols, including the key
``apply``/``revert`` reversibility contract for fix commands."""

from __future__ import annotations

from importdoctor.domain.models.dataset import Dataset
from importdoctor.domain.models.fix import CellEdit, Changeset, FixCommand, FixType
from importdoctor.domain.models.issue import CellRef
from tests.fakes.fake_dataset import FakeDataset


class _TrimCommand:
    """A minimal concrete FixCommand used to validate the protocol contract."""

    def __init__(self, edits: tuple[CellEdit, ...]) -> None:
        self._edits = edits

    @property
    def label(self) -> str:
        return "Trim whitespace"

    @property
    def targets(self) -> tuple[CellRef, ...]:
        return tuple(edit.ref for edit in self._edits)

    def apply(self, dataset: Dataset) -> None:
        for edit in self._edits:
            dataset.set(edit.ref.row, edit.ref.column, edit.new_value)

    def revert(self, dataset: Dataset) -> None:
        for edit in self._edits:
            dataset.set(edit.ref.row, edit.ref.column, edit.old_value)

    def to_changeset(self) -> Changeset:
        return Changeset(edits=tuple(sorted(self._edits, key=lambda e: (e.ref.row, e.ref.column))))


def test_fake_dataset_satisfies_dataset_protocol() -> None:
    ds = FakeDataset(columns=["name"], rows=[[" a "]])
    assert isinstance(ds, Dataset)


def test_command_satisfies_fixcommand_protocol() -> None:
    cmd = _TrimCommand(edits=())
    assert isinstance(cmd, FixCommand)


def test_apply_then_revert_is_identity() -> None:
    ds = FakeDataset(columns=["name", "city"], rows=[[" alice ", "NYC"], ["bob", " LA "]])
    edits = (
        CellEdit(CellRef(0, "name"), " alice ", "alice", FixType.TRIM),
        CellEdit(CellRef(1, "city"), " LA ", "LA", FixType.TRIM),
    )
    cmd = _TrimCommand(edits)

    cmd.apply(ds)
    assert ds.get(0, "name") == "alice"
    assert ds.get(1, "city") == "LA"

    cmd.revert(ds)
    assert ds.get(0, "name") == " alice "
    assert ds.get(1, "city") == " LA "


def test_targets_match_changeset_refs() -> None:
    edits = (
        CellEdit(CellRef(0, "name"), "a", "b", FixType.EDIT),
        CellEdit(CellRef(1, "name"), "c", "d", FixType.EDIT),
    )
    cmd = _TrimCommand(edits)
    assert set(cmd.targets) == {e.ref for e in cmd.to_changeset().edits}


def test_dataset_chunks_partition_all_rows_in_order() -> None:
    ds = FakeDataset(columns=["n"], rows=[[i] for i in range(10)])
    chunks = list(ds.chunks(size=4))
    assert [c.start_row for c in chunks] == [0, 4, 8]
    assert [c.n_rows for c in chunks] == [4, 4, 2]
    seen = [v for c in chunks for v in c.data["n"]]
    assert seen == list(range(10))
