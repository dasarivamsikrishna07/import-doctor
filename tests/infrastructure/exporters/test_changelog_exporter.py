"""Tests for the change-log sidecar exporter."""

from __future__ import annotations

import json
from pathlib import Path

from importdoctor.domain.models.export import ChangeLogFormat, ExportOptions
from importdoctor.domain.models.fix import CellEdit, Changeset, FixType
from importdoctor.domain.models.issue import CellRef
from importdoctor.infrastructure.exporters.changelog_exporter import ChangeLogExporter


def _changeset() -> Changeset:
    return Changeset(
        edits=(
            CellEdit(CellRef(0, "name"), " a ", "a", FixType.TRIM),
            CellEdit(CellRef(1, "name"), " b ", "b", FixType.TRIM),
        )
    )


def test_changelog_csv(tmp_path: Path) -> None:
    out = tmp_path / "cleaned.csv"
    options = ExportOptions(format_id="csv", change_log_format=ChangeLogFormat.CSV)
    path = ChangeLogExporter().write(_changeset(), str(out), options)
    assert path == str(tmp_path / "cleaned.changelog.csv")
    text = Path(path).read_text(encoding="utf-8")
    assert text.splitlines()[0] == "row,column,old_value,new_value,fix_type"
    assert "0,name, a ,a,trim" in text


def test_changelog_json(tmp_path: Path) -> None:
    out = tmp_path / "cleaned.csv"
    options = ExportOptions(format_id="csv", change_log_format=ChangeLogFormat.JSON)
    path = ChangeLogExporter().write(_changeset(), str(out), options)
    assert path.endswith(".changelog.json")
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    assert len(data["changes"]) == 2
    assert data["changes"][0]["new_value"] == "a"


def test_changelog_markdown(tmp_path: Path) -> None:
    out = tmp_path / "cleaned.csv"
    options = ExportOptions(format_id="csv", change_log_format=ChangeLogFormat.MARKDOWN)
    path = ChangeLogExporter().write(_changeset(), str(out), options)
    assert path.endswith(".changelog.md")
    text = Path(path).read_text(encoding="utf-8")
    assert text.startswith("# Change log")
    assert "| row | column" in text
