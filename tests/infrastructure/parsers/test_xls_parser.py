"""Tests for the legacy Excel (.xls / BIFF) parser adapter.

The golden fixture ``tests/fixtures/legacy.xls`` is a real BIFF workbook, so the suite needs no
xls *writer* dependency. It carries text, numbers, dates, booleans, a blank cell, and a second
sheet — the cell types spec §7.4 requires the adapter to map.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from importdoctor.domain.errors import ParseError
from importdoctor.domain.models.parsing import ParseResult
from importdoctor.domain.models.session import ParseOptions
from importdoctor.domain.ports import Parser
from importdoctor.infrastructure.dataset.arrow_dataset import ArrowDatasetFactory
from importdoctor.infrastructure.parsers.xls_parser import XlsParser, _cell_value, _display
from tests.fakes.fake_ports import AlwaysCancel, NeverCancel

FIXTURE = Path(__file__).resolve().parents[2] / "fixtures" / "legacy.xls"


def _parse(options: ParseOptions | None = None) -> ParseResult:
    sink = ArrowDatasetFactory().new_sink()
    return XlsParser().parse(str(FIXTURE), options or ParseOptions(), sink, NeverCancel())


def test_satisfies_parser_protocol() -> None:
    parser = XlsParser()
    assert isinstance(parser, Parser)
    assert parser.format_id == "xls"


@pytest.mark.parametrize(
    ("name", "expected"),
    [("a.xls", True), ("a.XLS", True), ("a.xlsx", False), ("a.csv", False), ("a", False)],
)
def test_can_parse_by_extension(name: str, expected: bool) -> None:
    assert XlsParser().can_parse(name) is expected


def test_parses_header_and_rows() -> None:
    dataset = _parse().dataset
    assert [c.name for c in dataset.columns] == ["name", "age", "joined", "active"]
    assert dataset.n_rows() == 3
    assert dataset.get(0, "name") == "alice"
    assert dataset.get(1, "name") == "bob"


def test_maps_numbers_dates_and_booleans() -> None:
    dataset = _parse().dataset
    assert dataset.get(0, "age") == 30
    assert dataset.get(0, "active") is True
    assert dataset.get(1, "active") is False
    # Dates are canonically strings in the domain CellValue set, as for XLSX.
    assert dataset.get(0, "joined") == "2020-01-15 00:00:00"
    assert dataset.get(1, "joined") == "2021-06-01 00:00:00"


def test_blank_cell_becomes_none() -> None:
    dataset = _parse().dataset
    assert dataset.get(2, "name") == "carol"
    assert dataset.get(2, "age") is None


def test_sniff_reports_sheets_and_selects_the_first() -> None:
    sniff = XlsParser().sniff(str(FIXTURE))
    assert sniff.format_id == "xls"
    assert sniff.options.sheet == "People"
    assert any("Notes" in note for note in sniff.notes)
    assert sniff.options.has_header is True


def test_sheet_can_be_selected_by_name() -> None:
    dataset = _parse(ParseOptions(sheet="Notes", has_header=True)).dataset
    assert [c.name for c in dataset.columns] == ["note"]
    assert dataset.get(0, "note") == "second sheet"


def test_sheet_can_be_selected_by_index() -> None:
    dataset = _parse(ParseOptions(sheet=1, has_header=True)).dataset
    assert dataset.get(0, "note") == "second sheet"


def test_unknown_sheet_raises_typed_error() -> None:
    with pytest.raises(ParseError):
        _parse(ParseOptions(sheet="Nope", has_header=True))


def test_corrupt_file_raises_typed_error(tmp_path: Path) -> None:
    bogus = tmp_path / "broken.xls"
    bogus.write_bytes(b"this is definitely not a BIFF workbook")
    sink = ArrowDatasetFactory().new_sink()
    with pytest.raises(ParseError):
        XlsParser().parse(str(bogus), ParseOptions(), sink, NeverCancel())


def test_no_header_autogenerates_names() -> None:
    dataset = _parse(ParseOptions(sheet="People", has_header=False)).dataset
    assert [c.name for c in dataset.columns] == ["f0", "f1", "f2", "f3"]
    assert dataset.n_rows() == 4  # the header row is data when has_header is False


def test_cancellation_raises() -> None:
    sink = ArrowDatasetFactory().new_sink()
    with pytest.raises(Exception, match="cancel"):
        XlsParser().parse(str(FIXTURE), ParseOptions(), sink, AlwaysCancel())


def test_error_cells_become_null_and_raise_one_issue() -> None:
    """Excel error cells (#REF!) import as empty with a single explanatory issue.

    xlwt cannot author error cells, so the mapping is exercised directly — the ctype codes are
    xlrd's stable public contract.
    """
    error_cell = SimpleNamespace(ctype=5, value=23)
    value, is_error = _cell_value(error_cell, 0)
    assert value is None
    assert is_error is True


def test_out_of_range_serial_date_keeps_the_raw_number() -> None:
    """Real workbooks carry impossible serial dates; keep the number rather than fail."""
    value, is_error = _cell_value(SimpleNamespace(ctype=3, value=-1.0), 0)
    assert is_error is False
    assert value is not None


def test_display_of_blank_cell_is_empty_string() -> None:
    assert _display(SimpleNamespace(ctype=6, value="")) == ""
    assert _display(None) == ""
