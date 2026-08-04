"""Tests for the concrete reversible commands."""

from __future__ import annotations

from importdoctor.domain.commands import DropRowsCommand, EditCommand, Transaction
from importdoctor.domain.models.fix import CellEdit, FixCommand, FixType
from importdoctor.domain.models.issue import CellRef
from tests.fakes.fake_dataset import FakeDataset


def _edit(row: int, col: str, old: str, new: str) -> CellEdit:
    return CellEdit(ref=CellRef(row, col), old_value=old, new_value=new, fix_type=FixType.EDIT)


def test_drop_rows_command_apply_and_revert() -> None:
    ds = FakeDataset(["name"], [["a"], ["b"], ["c"]])
    cmd = DropRowsCommand(label="dedupe", rows=(1,))
    assert isinstance(cmd, FixCommand)
    assert cmd.targets == ()
    assert cmd.row_count() == 1
    cmd.apply(ds)
    assert [ds.get(i, "name") for i in range(ds.n_rows())] == ["a", "c"]
    assert cmd.to_changeset().edits == ()
    cmd.revert(ds)
    assert [ds.get(i, "name") for i in range(ds.n_rows())] == ["a", "b", "c"]


def test_edit_then_drop_unwind_in_lifo_order() -> None:
    # The load-bearing invariant from ADR-006: LIFO revert restores the coordinate mapping.
    ds = FakeDataset(["name"], [["a"], ["b"], ["c"]])
    edit = EditCommand(label="e", edits=(_edit(2, "name", "c", "C"),))  # visible row 2 == "c"
    drop = DropRowsCommand(label="d", rows=(0,))  # hide "a"; "C" now at visible index 1
    edit.apply(ds)
    drop.apply(ds)
    assert [ds.get(i, "name") for i in range(ds.n_rows())] == ["b", "C"]
    drop.revert(ds)  # LIFO: undo the later command first
    edit.revert(ds)
    assert [ds.get(i, "name") for i in range(ds.n_rows())] == ["a", "b", "c"]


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
