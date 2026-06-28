"""Tests for the CSV/TSV exporter."""

from __future__ import annotations

from pathlib import Path

import pytest

from importdoctor.domain.errors import ExportError, OperationCancelled
from importdoctor.domain.models.export import ExportOptions, FormulaSafety
from importdoctor.infrastructure.exporters.csv_exporter import CsvExporter
from tests.fakes.fake_dataset import FakeDataset
from tests.fakes.fake_ports import AlwaysCancel, NeverCancel


def _opts(**kw: object) -> ExportOptions:
    base: dict[str, object] = {"format_id": "csv", "overwrite": True}
    base.update(kw)
    return ExportOptions(**base)  # type: ignore[arg-type]


def test_basic_csv_with_header(tmp_path: Path) -> None:
    ds = FakeDataset(["name", "age"], [["alice", 30], ["bob", 25]])
    out = tmp_path / "out.csv"
    result = CsvExporter().export(ds, str(out), _opts(), NeverCancel())
    assert out.read_bytes() == b"name,age\r\nalice,30\r\nbob,25\r\n"
    assert result.stats.rows_written == 2
    assert result.stats.columns_written == 2


def test_no_header_and_null_repr(tmp_path: Path) -> None:
    ds = FakeDataset(["a", "b"], [[1, None]])
    out = tmp_path / "o.csv"
    CsvExporter().export(ds, str(out), _opts(include_header=False, null_repr="NULL"), NeverCancel())
    assert out.read_bytes() == b"1,NULL\r\n"


def test_tsv_delimiter(tmp_path: Path) -> None:
    ds = FakeDataset(["a", "b"], [[1, 2]])
    out = tmp_path / "o.tsv"
    CsvExporter().export(ds, str(out), _opts(format_id="tsv", delimiter="\t"), NeverCancel())
    assert out.read_bytes() == b"a\tb\r\n1\t2\r\n"


def test_formula_injection_sanitized(tmp_path: Path) -> None:
    ds = FakeDataset(["f"], [["=SUM(A1:A2)"]])
    out = tmp_path / "o.csv"
    result = CsvExporter().export(ds, str(out), _opts(), NeverCancel())
    assert "'=SUM(A1:A2)" in out.read_text(encoding="utf-8")
    assert result.stats.sanitized_cells == 1


def test_formula_safety_none(tmp_path: Path) -> None:
    ds = FakeDataset(["f"], [["=x"]])
    out = tmp_path / "o.csv"
    result = CsvExporter().export(
        ds, str(out), _opts(sanitize_formulas=FormulaSafety.NONE), NeverCancel()
    )
    assert result.stats.sanitized_cells == 0


def test_utf8_bom(tmp_path: Path) -> None:
    ds = FakeDataset(["a"], [["x"]])
    out = tmp_path / "o.csv"
    CsvExporter().export(ds, str(out), _opts(write_bom=True), NeverCancel())
    assert out.read_bytes().startswith(b"\xef\xbb\xbf")


def test_overwrite_refused(tmp_path: Path) -> None:
    ds = FakeDataset(["a"], [["x"]])
    out = tmp_path / "o.csv"
    out.write_text("existing", encoding="utf-8")
    with pytest.raises(ExportError, match="already exists"):
        CsvExporter().export(ds, str(out), _opts(overwrite=False), NeverCancel())
    assert out.read_text(encoding="utf-8") == "existing"


def test_cancellation_leaves_no_file(tmp_path: Path) -> None:
    ds = FakeDataset(["a"], [["x"], ["y"]])
    out = tmp_path / "o.csv"
    with pytest.raises(OperationCancelled):
        CsvExporter().export(ds, str(out), _opts(), AlwaysCancel())
    assert not out.exists()


def test_progress_reaches_100(tmp_path: Path) -> None:
    ds = FakeDataset(["a"], [["x"]])
    seen: list[int] = []
    CsvExporter().export(
        ds, str(tmp_path / "o.csv"), _opts(), NeverCancel(), on_progress=seen.append
    )
    assert seen[-1] == 100


def test_parser_metadata() -> None:
    exporter = CsvExporter()
    assert exporter.format_id == "csv"
    assert "tsv" in exporter.extensions
    assert exporter.default_extension == "csv"
    assert exporter.supports(_opts())
    assert not exporter.supports(_opts(format_id="json"))
