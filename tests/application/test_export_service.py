"""Tests for the export service."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from importdoctor.application.services.export_service import ExportService
from importdoctor.domain.errors import UnsupportedFormatError, ValidationError
from importdoctor.domain.models.dataset import Dataset
from importdoctor.domain.models.export import ExportOptions, ExportResult
from importdoctor.domain.models.fix import CellEdit, Changeset, FixType
from importdoctor.domain.models.issue import CellRef
from importdoctor.domain.ports import CancellationToken, ProgressFn
from importdoctor.infrastructure.exporters.changelog_exporter import ChangeLogExporter
from importdoctor.infrastructure.registry import InMemoryRuleRegistry, build_default_registry
from tests.fakes.fake_dataset import FakeDataset


def test_export_via_registry(tmp_path: Path) -> None:
    ds = FakeDataset(["name"], [["alice"], ["bob"]])
    out = tmp_path / "o.json"
    service = ExportService(build_default_registry())
    result = service.export(ds, str(out), ExportOptions(format_id="json"))
    assert result.stats.rows_written == 2
    assert json.loads(out.read_text(encoding="utf-8")) == [{"name": "alice"}, {"name": "bob"}]


def test_unsupported_format_raises(tmp_path: Path) -> None:
    ds = FakeDataset(["a"], [["x"]])
    service = ExportService(build_default_registry())
    with pytest.raises(UnsupportedFormatError):
        service.export(ds, str(tmp_path / "o.weird"), ExportOptions(format_id="weird"))


class _RejectingExporter:
    format_id = "reject"
    extensions = frozenset({"reject"})
    default_extension = "reject"

    def supports(self, options: ExportOptions) -> bool:
        return False

    def export(  # pragma: no cover
        self,
        dataset: Dataset,
        path: str,
        options: ExportOptions,
        token: CancellationToken,
        on_progress: ProgressFn | None = None,
    ) -> ExportResult:
        raise AssertionError("should not be called")


def test_unsupported_options_raises(tmp_path: Path) -> None:
    registry = InMemoryRuleRegistry()
    registry.register_exporter(_RejectingExporter())
    service = ExportService(registry)
    ds = FakeDataset(["a"], [["x"]])
    with pytest.raises(ValidationError):
        service.export(ds, str(tmp_path / "o.reject"), ExportOptions(format_id="reject"))


def test_change_log_emitted(tmp_path: Path) -> None:
    ds = FakeDataset(["name"], [["a"]])
    out = tmp_path / "cleaned.csv"
    service = ExportService(build_default_registry(), ChangeLogExporter())
    changeset = Changeset(edits=(CellEdit(CellRef(0, "name"), " a ", "a", FixType.TRIM),))
    result = service.export(
        ds,
        str(out),
        ExportOptions(format_id="csv", emit_change_log=True),
        changeset=changeset,
    )
    assert result.change_log_path is not None
    assert Path(result.change_log_path).exists()


def test_no_change_log_without_writer(tmp_path: Path) -> None:
    ds = FakeDataset(["name"], [["a"]])
    out = tmp_path / "o.csv"
    service = ExportService(build_default_registry())  # no change-log writer injected
    result = service.export(
        ds,
        str(out),
        ExportOptions(format_id="csv", emit_change_log=True),
        changeset=Changeset(edits=()),
    )
    assert result.change_log_path is None
