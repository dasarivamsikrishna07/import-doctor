"""Tests for the fix service: propose -> apply -> undo -> redo, end to end."""

from __future__ import annotations

import pytest

from importdoctor.application.services.fix_service import FixService
from importdoctor.application.services.validation_service import ValidationService
from importdoctor.domain.errors import FixError
from importdoctor.domain.models.issue import Issue, Location, LocationScope, Severity
from importdoctor.domain.models.session import ParseOptions
from importdoctor.infrastructure.dataset.arrow_dataset import ArrowDataset, ArrowDatasetFactory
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


def test_auto_fix_without_fixer_raises() -> None:
    ds = FakeDataset(["email"], [[""]])
    service = FixService(ds, build_default_registry())
    with pytest.raises(FixError):
        service.auto_fix(_issue("completeness.required-field", 0, "email"))


def test_full_parse_validate_fix_flow(tmp_path) -> None:
    file = tmp_path / "dirty.csv"
    file.write_text('name\n"alice "\nbob\n', encoding="utf-8")
    registry = build_default_registry()
    sink = ArrowDatasetFactory().new_sink()
    result = CsvParser().parse(str(file), ParseOptions(), sink, NeverCancel())
    dataset: ArrowDataset = result.dataset
    report = ValidationService(registry).validate(dataset)
    ws_issues = [i for i in report.issues if i.rule_id == "whitespace.trim"]
    assert ws_issues
    service = FixService(dataset, registry)
    assert service.apply(service.bulk_fix("whitespace.trim", ws_issues)) is True
    assert dataset.get(0, "name") == "alice"
