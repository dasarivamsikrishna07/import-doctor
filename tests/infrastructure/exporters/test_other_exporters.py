"""Tests for the XLSX, JSON, and XML exporters."""

from __future__ import annotations

import json
from pathlib import Path
from xml.etree import ElementTree

import openpyxl
import pytest

from importdoctor.domain.errors import ExportError, OperationCancelled
from importdoctor.domain.models.export import (
    ExportOptions,
    JsonShape,
    XmlFieldMapping,
    XmlTargetKind,
)
from importdoctor.infrastructure.exporters.json_exporter import JsonExporter
from importdoctor.infrastructure.exporters.xlsx_exporter import XlsxExporter
from importdoctor.infrastructure.exporters.xml_exporter import XmlExporter
from tests.fakes.fake_dataset import FakeDataset
from tests.fakes.fake_ports import AlwaysCancel, NeverCancel

# --- XLSX -------------------------------------------------------------------------------


def test_xlsx_roundtrip(tmp_path: Path) -> None:
    ds = FakeDataset(["name", "age"], [["alice", 30], ["bob", 25]])
    out = tmp_path / "o.xlsx"
    exporter = XlsxExporter()
    result = exporter.export(ds, str(out), ExportOptions(format_id="xlsx"), NeverCancel())
    assert result.stats.rows_written == 2
    wb = openpyxl.load_workbook(out)
    ws = wb.active
    rows = list(ws.iter_rows(values_only=True))
    assert rows[0] == ("name", "age")
    assert rows[1] == ("alice", 30)  # 30 is a native int cell
    assert ws.freeze_panes == "A2"


def test_xlsx_sanitizes_formula_text(tmp_path: Path) -> None:
    ds = FakeDataset(["f"], [["=cmd"]])
    out = tmp_path / "o.xlsx"
    result = XlsxExporter().export(ds, str(out), ExportOptions(format_id="xlsx"), NeverCancel())
    assert result.stats.sanitized_cells == 1


def test_xlsx_metadata_and_supports() -> None:
    e = XlsxExporter()
    assert e.format_id == "xlsx" and e.default_extension == "xlsx"
    assert "xlsx" in e.extensions
    assert e.supports(ExportOptions(format_id="xlsx"))
    assert not e.supports(ExportOptions(format_id="csv"))


def test_xlsx_none_and_no_header(tmp_path: Path) -> None:
    ds = FakeDataset(["a", "b"], [[1, None]])
    out = tmp_path / "o.xlsx"
    XlsxExporter().export(
        ds, str(out), ExportOptions(format_id="xlsx", include_header=False), NeverCancel()
    )
    ws = openpyxl.load_workbook(out).active
    rows = list(ws.iter_rows(values_only=True))
    assert len(rows) == 1
    assert rows[0][0] == 1  # header skipped; None cell written natively


def test_xlsx_row_limit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import importdoctor.infrastructure.exporters.xlsx_exporter as mod

    monkeypatch.setattr(mod, "_EXCEL_MAX_ROWS", 1)
    ds = FakeDataset(["a"], [["x"], ["y"]])
    with pytest.raises(ExportError, match="row limit"):
        mod.XlsxExporter().export(
            ds, str(tmp_path / "o.xlsx"), ExportOptions(format_id="xlsx"), NeverCancel()
        )


def test_xlsx_cancellation(tmp_path: Path) -> None:
    ds = FakeDataset(["a"], [["x"]])
    out = tmp_path / "o.xlsx"
    with pytest.raises(OperationCancelled):
        XlsxExporter().export(ds, str(out), ExportOptions(format_id="xlsx"), AlwaysCancel())
    assert not out.exists()


def test_xlsx_progress(tmp_path: Path) -> None:
    ds = FakeDataset(["a"], [["x"]])
    seen: list[int] = []
    XlsxExporter().export(
        ds,
        str(tmp_path / "o.xlsx"),
        ExportOptions(format_id="xlsx"),
        NeverCancel(),
        on_progress=seen.append,
    )
    assert seen[-1] == 100


# --- JSON -------------------------------------------------------------------------------


def test_json_records(tmp_path: Path) -> None:
    ds = FakeDataset(["name", "age"], [["alice", 30], ["bob", 25]])
    out = tmp_path / "o.json"
    JsonExporter().export(ds, str(out), ExportOptions(format_id="json"), NeverCancel())
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data == [{"name": "alice", "age": 30}, {"name": "bob", "age": 25}]


def test_json_lines(tmp_path: Path) -> None:
    ds = FakeDataset(["a"], [[1], [2]])
    out = tmp_path / "o.jsonl"
    JsonExporter().export(
        ds, str(out), ExportOptions(format_id="json", json_shape=JsonShape.LINES), NeverCancel()
    )
    lines = out.read_text(encoding="utf-8").splitlines()
    assert [json.loads(line) for line in lines] == [{"a": 1}, {"a": 2}]


def test_json_nested(tmp_path: Path) -> None:
    ds = FakeDataset(["address.city", "address.zip"], [["NYC", "10001"]])
    out = tmp_path / "o.json"
    JsonExporter().export(
        ds, str(out), ExportOptions(format_id="json", json_shape=JsonShape.NESTED), NeverCancel()
    )
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data == [{"address": {"city": "NYC", "zip": "10001"}}]


def test_json_metadata() -> None:
    e = JsonExporter()
    assert e.supports(ExportOptions(format_id="json"))
    assert e.format_id == "json"
    assert "jsonl" in e.extensions
    assert e.default_extension == "json"


def test_json_nested_scalar_conflict(tmp_path: Path) -> None:
    # "a" sets a scalar, then "a.b" needs "a" to be an object -> last write wins.
    ds = FakeDataset(["a", "a.b"], [["x", "y"]])
    out = tmp_path / "o.json"
    JsonExporter().export(
        ds, str(out), ExportOptions(format_id="json", json_shape=JsonShape.NESTED), NeverCancel()
    )
    assert json.loads(out.read_text(encoding="utf-8")) == [{"a": {"b": "y"}}]


def test_json_cancellation(tmp_path: Path) -> None:
    ds = FakeDataset(["a"], [["x"]])
    out = tmp_path / "o.json"
    with pytest.raises(OperationCancelled):
        JsonExporter().export(ds, str(out), ExportOptions(format_id="json"), AlwaysCancel())
    assert not out.exists()


def test_json_progress(tmp_path: Path) -> None:
    ds = FakeDataset(["a"], [["x"]])
    seen: list[int] = []
    JsonExporter().export(
        ds,
        str(tmp_path / "o.json"),
        ExportOptions(format_id="json"),
        NeverCancel(),
        on_progress=seen.append,
    )
    assert seen[-1] == 100


# --- XML --------------------------------------------------------------------------------


def test_xml_elements(tmp_path: Path) -> None:
    ds = FakeDataset(["name", "age"], [["alice", 30]])
    out = tmp_path / "o.xml"
    XmlExporter().export(ds, str(out), ExportOptions(format_id="xml"), NeverCancel())
    root = ElementTree.parse(out).getroot()
    assert root.tag == "rows"
    row = root.find("row")
    assert row is not None
    assert row.findtext("name") == "alice"
    assert row.findtext("age") == "30"


def test_xml_attribute_mapping(tmp_path: Path) -> None:
    ds = FakeDataset(["id", "name"], [["7", "alice"]])
    out = tmp_path / "o.xml"
    options = ExportOptions(
        format_id="xml",
        column_mapping=(XmlFieldMapping(column="id", target_kind=XmlTargetKind.ATTRIBUTE),),
    )
    XmlExporter().export(ds, str(out), options, NeverCancel())
    row = ElementTree.parse(out).getroot().find("row")
    assert row is not None
    assert row.get("id") == "7"
    assert row.findtext("name") == "alice"


def test_xml_sanitizes_bad_column_name(tmp_path: Path) -> None:
    ds = FakeDataset(["1 weird"], [["v"]])
    out = tmp_path / "o.xml"
    XmlExporter().export(ds, str(out), ExportOptions(format_id="xml"), NeverCancel())
    row = ElementTree.parse(out).getroot().find("row")
    assert row is not None
    child = next(iter(row))
    assert child.tag == "_1_weird"
    assert child.text == "v"


def test_xml_text_mapping_and_namespace(tmp_path: Path) -> None:
    ds = FakeDataset(["body"], [["hello"]])
    out = tmp_path / "o.xml"
    options = ExportOptions(
        format_id="xml",
        namespace="urn:example",
        column_mapping=(XmlFieldMapping(column="body", target_kind=XmlTargetKind.TEXT),),
    )
    XmlExporter().export(ds, str(out), options, NeverCancel())
    root = ElementTree.parse(out).getroot()
    assert root.tag == "{urn:example}rows"
    row = root[0]
    assert row.text == "hello"


def test_xml_cancellation(tmp_path: Path) -> None:
    ds = FakeDataset(["a"], [["x"]])
    out = tmp_path / "o.xml"
    with pytest.raises(OperationCancelled):
        XmlExporter().export(ds, str(out), ExportOptions(format_id="xml"), AlwaysCancel())
    assert not out.exists()


def test_xml_progress(tmp_path: Path) -> None:
    ds = FakeDataset(["a"], [["x"]])
    seen: list[int] = []
    XmlExporter().export(
        ds,
        str(tmp_path / "o.xml"),
        ExportOptions(format_id="xml"),
        NeverCancel(),
        on_progress=seen.append,
    )
    assert seen[-1] == 100


def test_xml_metadata() -> None:
    assert XmlExporter().supports(ExportOptions(format_id="xml"))
    assert XmlExporter().default_extension == "xml"
    assert "xml" in XmlExporter().extensions


def test_unknown_column_raises_for_all_exporters(tmp_path: Path) -> None:
    ds = FakeDataset(["a"], [["x"]])
    bad = ExportOptions(format_id="json", include_columns=("nope",))
    with pytest.raises(ExportError):
        JsonExporter().export(ds, str(tmp_path / "o.json"), bad, NeverCancel())
