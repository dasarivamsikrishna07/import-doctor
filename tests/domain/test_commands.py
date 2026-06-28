"""Tests for the concrete reversible commands."""

from __future__ import annotations

from importdoctor.domain.commands import EditCommand, Transaction
from importdoctor.domain.models.fix import CellEdit, FixCommand, FixType
from importdoctor.domain.models.issue import CellRef
from tests.fakes.fake_dataset import FakeDataset


def _edit(row: int, col: str, old: str, new: str) -> CellEdit:
    return CellEdit(ref=CellRef(row, col), old_value=old, new_value=new, fix_type=FixType.EDIT)


def test_edit_command_apply_and_revert() -> None:
    ds = FakeDataset(["name"], [["a"], ["b"]])
    cmd = EditCommand(label="x", edits=(_edit(0, "name", "a", "A"), _edit(1, "name", "b", "B")))
    assert isinstance(cmd, FixCommand)
    cmd.apply(ds)
    assert [ds.get(i, "name") for i in (0, 1)] == ["A", "B"]
    cmd.revert(ds)
    assert [ds.get(i, "name") for i in (0, 1)] == ["a", "b"]


def test_edit_command_targets_and_changeset() -> None:
    cmd = EditCommand(label="x", edits=(_edit(1, "name", "b", "B"), _edit(0, "name", "a", "A")))
    assert set(cmd.targets) == {CellRef(0, "name"), CellRef(1, "name")}
    changeset = cmd.to_changeset()
    # changeset edits are ordered by (row, column)
    assert [e.ref.row for e in changeset.edits] == [0, 1]
    assert cmd.cell_count() == 2


def test_transaction_applies_and_reverts_children() -> None:
    ds = FakeDataset(["name"], [["a"]])
    c1 = EditCommand(label="1", edits=(_edit(0, "name", "a", "b"),))
    c2 = EditCommand(label="2", edits=(_edit(0, "name", "b", "c"),))
    txn = Transaction(label="group", children=(c1, c2))
    assert isinstance(txn, FixCommand)
    txn.apply(ds)
    assert ds.get(0, "name") == "c"
    txn.revert(ds)
    assert ds.get(0, "name") == "a"
    assert txn.cell_count() == 1
