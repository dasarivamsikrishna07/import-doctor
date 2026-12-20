"""Tests for the XLSX parser."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path

import openpyxl
import pytest

from importdoctor.domain.errors import OperationCancelled, ParseError
from importdoctor.domain.models.parsing import ParseResult
from importdoctor.domain.models.session import ParseOptions
from importdoctor.domain.ports import Parser
from importdoctor.domain.types import CellValue
from importdoctor.infrastructure.dataset.arrow_dataset import ArrowDatasetFactory
from importdoctor.infrastructure.parsers.xlsx_parser import XlsxParser
from tests.fakes.fake_ports import AlwaysCancel, NeverCancel


def _make_xlsx(
    path: Path,
    rows: Sequence[Sequence[CellValue]],
    *,
    sheets: Mapping[str, Sequence[Sequence[CellValue]]] | None = None,
) -> Path:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Data"
    for row in rows:
        ws.append(row)
    for name, sheet_rows in (sheets or {}).items():
        extra = wb.create_sheet(name)
        for row in sheet_rows:
            extra.append(row)
    wb.save(path)
    return path


def _parse(path: Path, options: ParseOptions | None = None) -> ParseResult:
    sink = ArrowDatasetFactory().new_sink()
    return XlsxParser().parse(
        str(path), options or ParseOptions(format_id="xlsx"), sink, NeverCancel()
    )


def test_is_parser_and_can_parse() -> None:
    parser = XlsxParser()
    assert isinstance(parser, Parser)
    assert parser.format_id == "xlsx"
    assert parser.can_parse("a.xlsx")
    assert not parser.can_parse("a.csv")


def test_parse_with_header(tmp_path: Path) -> None:
    f = _make_xlsx(tmp_path / "d.xlsx", [["name", "age"], ["alice", 30], ["bob", 25]])
    result = _parse(f)
    ds = result.dataset
    assert [c.name for c in ds.columns] == ["name", "age"]
    assert ds.n_rows() == 2
    assert ds.get(0, "name") == "alice"
    assert ds.get(1, "age") == 25
    assert result.stats.rows_emitted == 2


def test_sniff_lists_sheets(tmp_path: Path) -> None:
    f = _make_xlsx(tmp_path / "d.xlsx", [["name"], ["x"]], sheets={"Second": [["q"]]})
    sniff = XlsxParser().sniff(str(f))
    assert sniff.format_id == "xlsx"
    assert sniff.options.sheet == "Data"
    assert any("Second" in note for note in sniff.notes)


def test_sheet_selection(tmp_path: Path) -> None:
    f = _make_xlsx(tmp_path / "d.xlsx", [["a"], [1]], sheets={"Other": [["b"], [2]]})
    ds = _parse(f, ParseOptions(format_id="xlsx", sheet="Other", has_header=True)).dataset
    assert [c.name for c in ds.columns] == ["b"]
    assert ds.get(0, "b") == 2


def test_no_header_autogenerates(tmp_path: Path) -> None:
    f = _make_xlsx(tmp_path / "d.xlsx", [[1, 2], [3, 4]])
    ds = _parse(f, ParseOptions(format_id="xlsx", sheet="Data", has_header=False)).dataset
    assert [c.name for c in ds.columns] == ["f0", "f1"]
    assert ds.n_rows() == 2


def test_empty_sheet(tmp_path: Path) -> None:
    f = _make_xlsx(tmp_path / "d.xlsx", [])
    result = _parse(f)
    assert result.dataset.n_rows() == 0
    assert any(i.rule_id == "parser.xlsx.empty-input" for i in result.issues)


def test_cancellation(tmp_path: Path) -> None:
    f = _make_xlsx(tmp_path / "d.xlsx", [["a"], ["1"], ["2"]])
    sink = ArrowDatasetFactory().new_sink()
    with pytest.raises(OperationCancelled):
        XlsxParser().parse(
            str(f), ParseOptions(format_id="xlsx", sheet="Data"), sink, AlwaysCancel()
        )


def test_bad_file_raises_parse_error(tmp_path: Path) -> None:
    bad = tmp_path / "d.xlsx"
    bad.write_text("not really xlsx", encoding="utf-8")
    with pytest.raises(ParseError):
        _parse(bad)


def test_sniff_preview_truncates_and_detects_header(tmp_path: Path) -> None:
    rows: list[list[CellValue]] = [["name", "age"]]
    rows += [[f"n{i}", i] for i in range(15)]
    f = _make_xlsx(tmp_path / "d.xlsx", rows)
    sniff = XlsxParser().sniff(str(f))
    assert sniff.options.has_header is True
    assert len(sniff.sample_preview) == 10  # _PREVIEW_ROWS


def test_numeric_first_row_means_no_header(tmp_path: Path) -> None:
    f = _make_xlsx(tmp_path / "d.xlsx", [[1, 2], [3, 4]])
    assert XlsxParser().sniff(str(f)).options.has_header is False


def test_skip_rows(tmp_path: Path) -> None:
    f = _make_xlsx(tmp_path / "d.xlsx", [["preamble"], ["name"], ["alice"]])
    ds = _parse(
        f, ParseOptions(format_id="xlsx", sheet="Data", has_header=True, skip_rows=1)
    ).dataset
    assert [c.name for c in ds.columns] == ["name"]
    assert ds.get(0, "name") == "alice"


def test_chunked_streaming(tmp_path: Path) -> None:
    f = _make_xlsx(tmp_path / "d.xlsx", [["a"], [1], [2], [3]])
    ds = _parse(f, ParseOptions(format_id="xlsx", sheet="Data", chunk_rows=1)).dataset
    assert ds.n_rows() == 3


def test_sheet_by_index(tmp_path: Path) -> None:
    f = _make_xlsx(tmp_path / "d.xlsx", [["a"], [1]], sheets={"Other": [["b"], [2]]})
    ds = _parse(f, ParseOptions(format_id="xlsx", sheet=1, has_header=True)).dataset
    assert [c.name for c in ds.columns] == ["b"]


def test_empty_sheet_sniff(tmp_path: Path) -> None:
    f = _make_xlsx(tmp_path / "d.xlsx", [])
    assert XlsxParser().sniff(str(f)).options.has_header is True
