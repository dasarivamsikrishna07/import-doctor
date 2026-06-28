"""Tests for the undo/redo command stack."""

from __future__ import annotations

import pytest

from importdoctor.application.commands.command_stack import CommandStack
from importdoctor.domain.commands import EditCommand
from importdoctor.domain.models.fix import CellEdit, FixType
from importdoctor.domain.models.issue import CellRef
from tests.fakes.fake_dataset import FakeDataset


def _cmd(label: str, row: int, old: str, new: str) -> EditCommand:
    edit = CellEdit(ref=CellRef(row, "name"), old_value=old, new_value=new, fix_type=FixType.EDIT)
    return EditCommand(label=label, edits=(edit,))


def test_commit_apply_undo_redo() -> None:
    ds = FakeDataset(["name"], [["a"]])
    stack = CommandStack(ds)
    stack.commit(_cmd("c1", 0, "a", "b"))
    assert ds.get(0, "name") == "b"
    assert stack.can_undo() and not stack.can_redo()
    stack.undo()
    assert ds.get(0, "name") == "a"
    assert stack.can_redo()
    stack.redo()
    assert ds.get(0, "name") == "b"


def test_new_commit_clears_redo() -> None:
    ds = FakeDataset(["name"], [["a"]])
    stack = CommandStack(ds)
    stack.commit(_cmd("c1", 0, "a", "b"))
    stack.undo()
    assert stack.can_redo()
    stack.commit(_cmd("c2", 0, "a", "z"))
    assert not stack.can_redo()
    assert ds.get(0, "name") == "z"


def test_undo_redo_empty_is_noop() -> None:
    stack = CommandStack(FakeDataset(["name"], [["a"]]))
    assert stack.undo() is None
    assert stack.redo() is None


def test_jump_to_replays_history() -> None:
    ds = FakeDataset(["name"], [["a"]])
    stack = CommandStack(ds)
    stack.commit(_cmd("c1", 0, "a", "b"))
    stack.commit(_cmd("c2", 0, "b", "c"))
    stack.jump_to(0)
    assert ds.get(0, "name") == "a"
    stack.jump_to(2)
    assert ds.get(0, "name") == "c"
    assert stack.labels() == ("c1", "c2")


def test_jump_to_negative_raises() -> None:
    with pytest.raises(ValueError, match="index must be >= 0"):
        CommandStack(FakeDataset(["name"], [["a"]])).jump_to(-1)


def test_dirty_marker() -> None:
    ds = FakeDataset(["name"], [["a"]])
    stack = CommandStack(ds)
    assert not stack.is_dirty()
    stack.commit(_cmd("c1", 0, "a", "b"))
    assert stack.is_dirty()
    stack.mark_saved()
    assert not stack.is_dirty()
    stack.undo()
    assert stack.is_dirty()
