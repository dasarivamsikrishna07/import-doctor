"""Tests for the CSV/TSV parser adapter."""

from __future__ import annotations

from pathlib import Path

import pytest

from importdoctor.domain.errors import OperationCancelled
from importdoctor.domain.models.parsing import ParseResult
from importdoctor.domain.models.session import ParseOptions
from importdoctor.domain.ports import Parser
from importdoctor.infrastructure.dataset.arrow_dataset import ArrowDatasetFactory
from importdoctor.infrastructure.parsers.csv_parser import CsvParser
from tests.fakes.fake_ports import AlwaysCancel, NeverCancel


def _parse(path: Path, options: ParseOptions | None = None) -> ParseResult:
    sink = ArrowDatasetFactory().new_sink()
    return CsvParser().parse(str(path), options or ParseOptions(), sink, NeverCancel())


def _write(path: Path, content: str, *, encoding: str = "utf-8") -> Path:
    path.write_text(content, encoding=encoding)
    return path


def test_satisfies_parser_protocol() -> None:
    parser = CsvParser()
    assert isinstance(parser, Parser)
    assert parser.format_id == "csv"


def test_ragged_row_raises_parse_error(tmp_path: Path) -> None:
    from importdoctor.domain.errors import ParseError

    file = _write(tmp_path / "ragged.csv", "a,b\n1,2,3\n")
    with pytest.raises(ParseError):
        _parse(file)


@pytest.mark.parametrize(
    ("name", "expected"),
    [("a.csv", True), ("a.TSV", True), ("a.txt", True), ("a.xlsx", False), ("a", False)],
)
def test_can_parse_by_extension(name: str, expected: bool) -> None:
    assert CsvParser().can_parse(name) is expected


def test_parse_basic_comma(tmp_path: Path) -> None:
    file = _write(tmp_path / "people.csv", "name,age\nalice,30\nbob,25\n")
    result = _parse(file)
    ds = result.dataset
    assert [c.name for c in ds.columns] == ["name", "age"]
    assert ds.n_rows() == 2
    assert ds.get(0, "name") == "alice"
    assert ds.get(1, "age") == 25
    assert result.stats.rows_emitted == 2


def test_sniff_detects_semicolon(tmp_path: Path) -> None:
    file = _write(tmp_path / "s.csv", "a;b;c\n1;2;3\n4;5;6\n")
    sniff = CsvParser().sniff(str(file))
    assert sniff.options.delimiter == ";"
    assert sniff.format_id == "csv"


def test_parse_autodetects_delimiter(tmp_path: Path) -> None:
    file = _write(tmp_path / "s.csv", "a;b\nx;y\n")
    ds = _parse(file).dataset
    assert [c.name for c in ds.columns] == ["a", "b"]
    assert ds.get(0, "b") == "y"


def test_parse_tab_delimited(tmp_path: Path) -> None:
    file = _write(tmp_path / "t.tsv", "a\tb\n1\t2\n")
    ds = _parse(file).dataset
    assert [c.name for c in ds.columns] == ["a", "b"]
    assert ds.get(0, "a") == 1


def test_null_tokens_become_none(tmp_path: Path) -> None:
    file = _write(tmp_path / "n.csv", "a,b\n1,\n2,NA\n")
    ds = _parse(file).dataset
    assert ds.get(0, "b") is None
    assert ds.get(1, "b") is None


def test_utf8_bom_is_stripped(tmp_path: Path) -> None:
    file = _write(tmp_path / "bom.csv", "﻿name,age\nalice,30\n", encoding="utf-8")
    sniff = CsvParser().sniff(str(file))
    assert sniff.detected_encoding == "utf-8-sig"
    ds = _parse(file).dataset
    assert [c.name for c in ds.columns] == ["name", "age"]


def test_no_header_autogenerates_names(tmp_path: Path) -> None:
    file = _write(tmp_path / "h.csv", "1,2,3\n4,5,6\n")
    ds = _parse(file, ParseOptions(has_header=False, delimiter=",", encoding="utf-8")).dataset
    assert [c.name for c in ds.columns] == ["f0", "f1", "f2"]
    assert ds.n_rows() == 2


def test_empty_file_yields_empty_dataset_and_info_issue(tmp_path: Path) -> None:
    file = _write(tmp_path / "empty.csv", "")
    result = _parse(file)
    assert result.dataset.n_rows() == 0
    assert any(issue.rule_id == "parser.csv.empty-input" for issue in result.issues)


def test_cancellation_raises(tmp_path: Path) -> None:
    file = _write(tmp_path / "c.csv", "a,b\n1,2\n3,4\n")
    sink = ArrowDatasetFactory().new_sink()
    with pytest.raises(OperationCancelled):
        CsvParser().parse(str(file), ParseOptions(), sink, AlwaysCancel())


def test_progress_callback_reports_completion(tmp_path: Path) -> None:
    file = _write(tmp_path / "p.csv", "a,b\n1,2\n")
    seen: list[int] = []
    sink = ArrowDatasetFactory().new_sink()
    CsvParser().parse(str(file), ParseOptions(), sink, NeverCancel(), on_progress=seen.append)
    assert seen[-1] == 100


def test_non_ascii_beyond_sniff_budget_still_parses(tmp_path: Path) -> None:
    """A file that is ASCII for longer than the sniff budget, then isn't, must still open.

    Regression: detection saw an all-ASCII prefix, reported "ascii", and the full read then
    raised UnicodeDecodeError on the first accented byte — which is what real municipal
    exports look like (plain ASCII for megabytes, then an accented street name).
    """
    from importdoctor.constants import SNIFF_BUDGET_BYTES

    rows = ["name,city"]
    size = len(rows[0]) + 1
    while size <= SNIFF_BUDGET_BYTES:
        rows.append("alice,boston")
        size += len(rows[-1]) + 1
    rows.append("josé,montréal")

    path = _write(tmp_path / "late_utf8.csv", "\n".join(rows) + "\n")
    result = _parse(path)

    assert result.dataset.n_rows() == len(rows) - 1
    assert result.dataset.get(result.dataset.n_rows() - 1, "name") == "josé"


def test_sniff_does_not_read_the_whole_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sniffing must read only the budget, never slurp the file (bounded memory, rule 12)."""

    def _forbidden(self: Path) -> bytes:
        raise AssertionError("sniff must not read the entire file into memory")

    path = _write(tmp_path / "sniff.csv", "name,city\nalice,boston\n")
    monkeypatch.setattr(Path, "read_bytes", _forbidden)

    assert CsvParser().sniff(str(path)).format_id == "csv"


def _late_typed_column_file(path: Path) -> Path:
    """A CSV whose second column is empty for pyarrow's whole first block, then isn't.

    This is the shape that broke on real municipal data: pyarrow infers the column as null
    from block one and then raises when block two carries text.
    """
    filler = "1,\n" * 400_000  # > the 1MB pyarrow block, so the inference is locked in
    path.write_text("a,b\n" + filler + "2,hello\n2,world\n", encoding="utf-8")
    return path


def test_late_typed_column_recovers_via_pandas_fallback(tmp_path: Path) -> None:
    """A well-formed file must open even when pyarrow's block-one inference is wrong."""
    path = _late_typed_column_file(tmp_path / "late_type.csv")

    result = _parse(path)

    assert result.dataset.n_rows() == 400_002
    assert [i.rule_id for i in result.issues] == ["parser.csv.fallback-engaged"]
    assert result.dataset.get(400_000, "b") == "hello"
    assert result.dataset.get(400_001, "b") == "world"


def test_fail_policy_still_refuses_the_file(tmp_path: Path) -> None:
    """on_bad_row=FAIL opts out of recovery and surfaces a typed ParseError."""
    from importdoctor.domain.errors import ParseError
    from importdoctor.domain.models.session import BadRowPolicy

    path = _late_typed_column_file(tmp_path / "late_type_fail.csv")

    with pytest.raises(ParseError):
        _parse(path, ParseOptions(on_bad_row=BadRowPolicy.FAIL))


def test_skip_policy_recovers_without_recording_each_row(tmp_path: Path) -> None:
    """on_bad_row=SKIP takes the single-pass recovery path and still yields every good row."""
    from importdoctor.domain.models.session import BadRowPolicy

    path = _late_typed_column_file(tmp_path / "late_type_skip.csv")

    result = _parse(path, ParseOptions(on_bad_row=BadRowPolicy.SKIP))

    assert result.dataset.n_rows() == 400_002
    assert result.dataset.get(400_001, "b") == "world"


def test_ragged_row_after_first_block_is_recovered_and_reported(tmp_path: Path) -> None:
    """A malformed row deep in a large file is skipped and reported, not fatal.

    A ragged row inside pyarrow's first block still fails at open() (covered above). Past that
    boundary the recovery path takes over: the good rows import and the bad one becomes an
    Issue, which is what on_bad_row=RECORD_ISSUE promises.
    """
    good = "1,2\n" * 400_000
    path = _write(tmp_path / "ragged_late.csv", "a,b\n" + good + "9,9,9\n" + "3,4\n")

    result = _parse(path)

    assert any(issue.rule_id == "parser.csv.malformed-row" for issue in result.issues)
    assert result.dataset.n_rows() == 400_001  # every well-formed row survived
    assert result.dataset.get(400_000, "a") == "3"


def test_chunk_len_of_a_column_less_chunk_is_zero() -> None:
    from importdoctor.infrastructure.parsers.csv_parser import _chunk_len

    assert _chunk_len({}) == 0
