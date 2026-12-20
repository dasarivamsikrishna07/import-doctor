"""Tests for the fix service: propose -> apply -> undo -> redo, end to end."""

from __future__ import annotations

from pathlib import Path

import pytest

from importdoctor.application.services.fix_service import FixService
from importdoctor.application.services.validation_service import ValidationService
from importdoctor.domain.errors import FixError
from importdoctor.domain.models.issue import Issue, Location, LocationScope, Severity
from importdoctor.domain.models.session import ParseOptions
from importdoctor.infrastructure.dataset.arrow_dataset import ArrowDatasetFactory
from importdoctor.infrastructure.parsers.csv_parser import CsvParser
from importdoctor.infrastructure.registry import build_default_registry
from tests.fakes.fake_dataset import FakeDataset
from tests.fakes.fake_ports import NeverCancel


def _issue(rule_id: str, row: int, col: str) -> Issue:
    return Issue(rule_id, Severity.WARNING, "m", Location(LocationScope.CELL, row, col))


def test_auto_fix_apply_undo_redo() -> None:
    ds = FakeDataset(["name"], [[" bob "]])
    service = FixService(ds, build_default_registry())
    preview = service.auto_fix(_issue("whitespace.trim", 0, "name"))
    assert preview.affected_cells == 1
    assert ds.get(0, "name") == " bob "  # preview does not mutate
    assert service.apply(preview) is True
    assert ds.get(0, "name") == "bob"
    assert service.is_dirty()
    assert service.undo() is True
    assert ds.get(0, "name") == " bob "
    assert service.redo() is True
    assert ds.get(0, "name") == "bob"
    assert service.history() == ("Trim whitespace",)


def test_bulk_fix_one_transaction() -> None:
    ds = FakeDataset(["name"], [[" a "], ["b "], ["c"]])
    service = FixService(ds, build_default_registry())
    issues = [_issue("whitespace.trim", 0, "name"), _issue("whitespace.trim", 1, "name")]
    preview = service.bulk_fix("whitespace.trim", issues)
    assert preview.affected_cells == 2
    assert service.apply(preview) is True
    assert [ds.get(i, "name") for i in (0, 1, 2)] == ["a", "b", "c"]
    # one undo reverts the whole bulk
    service.undo()
    assert [ds.get(i, "name") for i in (0, 1)] == [" a ", "b "]


def test_apply_noop_returns_false() -> None:
    ds = FakeDataset(["name"], [["clean"]])
    service = FixService(ds, build_default_registry())
    # A whitespace fix on an already-clean cell yields no edits.
    issues = [_issue("whitespace.trim", 0, "name")]
    preview = service.bulk_fix("whitespace.trim", issues)
    assert service.apply(preview) is False
    assert not service.is_dirty()


def test_preview_from_fixes_applies_external_fixes() -> None:
    from importdoctor.domain.models.issue import CellRef
    from importdoctor.domain.rules.base import Fix

    ds = FakeDataset(["c"], [["x"], ["y"]])
    service = FixService(ds, build_default_registry())
    fixes = [
        Fix("normalize.email", CellRef(0, "c"), "x", "X", label="n"),
        Fix("normalize.email", CellRef(1, "c"), "y", "Y", label="n"),
    ]
    preview = service.preview_from_fixes(fixes, label="Normalize")
    assert preview.affected_cells == 2
    assert service.apply(preview) is True
    assert [ds.get(i, "c") for i in (0, 1)] == ["X", "Y"]
    assert service.undo() is True  # reversible like any other command
    assert [ds.get(i, "c") for i in (0, 1)] == ["x", "y"]


def test_cell_edit_journal_reflects_committed_edits() -> None:
    ds = FakeDataset(["name"], [[" a "], [" b "]])
    service = FixService(ds, build_default_registry())
    assert service.cell_edit_journal() == ()
    service.apply(service.bulk_fix("whitespace.trim", [_issue("whitespace.trim", 0, "name")]))
    service.apply(service.bulk_fix("whitespace.trim", [_issue("whitespace.trim", 1, "name")]))
    journal = service.cell_edit_journal()
    assert [(e.ref.row, e.new_value) for e in journal] == [(0, "a"), (1, "b")]


def test_seed_journal_rehydrates_history_without_reapplying() -> None:
    # Simulate a restore: edits already on staging; seed the journal so undo + re-save work.
    from importdoctor.domain.models.fix import CellEdit, FixType
    from importdoctor.domain.models.issue import CellRef

    ds = FakeDataset(["name"], [["A"]])  # value already "restored" to A
    service = FixService(ds, build_default_registry())
    edit = CellEdit(ref=CellRef(0, "name"), old_value="a", new_value="A", fix_type=FixType.EDIT)
    service.seed_journal([edit])
    assert service.is_dirty() is False  # seeded state is the saved baseline
    assert ds.get(0, "name") == "A"  # not re-applied (still A)
    assert service.cell_edit_journal() == (edit,)  # re-save would preserve it
    assert service.undo() is True
    assert ds.get(0, "name") == "a"  # undo reverts to the pre-edit value


def test_seed_empty_journal_is_clean() -> None:
    ds = FakeDataset(["name"], [["a"]])
    service = FixService(ds, build_default_registry())
    service.seed_journal([])
    assert service.cell_edit_journal() == ()
    assert service.is_dirty() is False


def test_drop_rows_is_reversible() -> None:
    ds = FakeDataset(["name"], [["a"], ["b"], ["c"]])
    service = FixService(ds, build_default_registry())
    assert service.drop_rows([]) is False  # nothing to remove
    assert service.drop_rows([1]) is True  # default label
    assert [ds.get(i, "name") for i in range(ds.n_rows())] == ["a", "c"]
    assert service.history() == ("Remove 1 row(s)",)
    assert service.undo() is True
    assert [ds.get(i, "name") for i in range(ds.n_rows())] == ["a", "b", "c"]


def test_auto_fix_without_fixer_raises() -> None:
    ds = FakeDataset(["email"], [[""]])
    service = FixService(ds, build_default_registry())
    with pytest.raises(FixError):
        service.auto_fix(_issue("completeness.required_missing", 0, "email"))


def test_full_parse_validate_fix_flow(tmp_path: Path) -> None:
    file = tmp_path / "dirty.csv"
    file.write_text('name\n"alice "\nbob\n', encoding="utf-8")
    registry = build_default_registry()
    sink = ArrowDatasetFactory().new_sink()
    result = CsvParser().parse(str(file), ParseOptions(), sink, NeverCancel())
    dataset = result.dataset
    report = ValidationService(registry).validate(dataset)
    ws_issues = [i for i in report.issues if i.rule_id == "whitespace.trim"]
    assert ws_issues
    service = FixService(dataset, registry)
    assert service.apply(service.bulk_fix("whitespace.trim", ws_issues)) is True
    assert dataset.get(0, "name") == "alice"
