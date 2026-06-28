"""Tests for the import service and the full parse -> validate flow."""

from __future__ import annotations

from pathlib import Path

import pytest

from importdoctor.application.services.import_service import ImportService
from importdoctor.application.services.validation_service import ValidationService
from importdoctor.domain.errors import UnsupportedFormatError
from importdoctor.infrastructure.dataset.arrow_dataset import ArrowDatasetFactory
from importdoctor.infrastructure.registry import build_default_registry


def _service() -> ImportService:
    return ImportService(build_default_registry(), ArrowDatasetFactory())


def test_open_csv_returns_dataset(tmp_path: Path) -> None:
    file = tmp_path / "people.csv"
    file.write_text("name,age\nalice,30\nbob,25\n", encoding="utf-8")
    result = _service().open(str(file))
    assert [c.name for c in result.dataset.columns] == ["name", "age"]
    assert result.dataset.n_rows() == 2


def test_parser_for_unsupported_format_raises() -> None:
    with pytest.raises(UnsupportedFormatError):
        _service().parser_for("data.parquet")


def test_parse_then_validate_end_to_end(tmp_path: Path) -> None:
    file = tmp_path / "dirty.csv"
    # "alice " has a trailing space -> whitespace.trim should fire.
    file.write_text('name,city\n"alice ",NYC\nbob,LA\n', encoding="utf-8")
    registry = build_default_registry()
    imported = ImportService(registry, ArrowDatasetFactory()).open(str(file))
    report = ValidationService(registry).validate(imported.dataset)
    assert any(issue.rule_id == "whitespace.trim" for issue in report.issues)
