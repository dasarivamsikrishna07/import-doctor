"""Regression tests for reader integrity — the checks that the rows handed back are the file's.

Every case here comes from a defect found by feeding the parser deliberately broken files. The
headline one: a single stray quotation mark made the reader absorb the following record into the
previous field and report that nothing was skipped.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from importdoctor.infrastructure.parsers.integrity import (
    expected_data_rows,
    scan_source_shape,
)


def _write(tmp_path: Path, name: str, data: bytes) -> str:
    path = tmp_path / name
    path.write_bytes(data)
    return str(path)


# --- quote parity -----------------------------------------------------------------------------


def test_unterminated_quote_is_detected(tmp_path: Path) -> None:
    """The defect that blocked the 1.0 release.

    id,name / 1,"Ada Lovelace / 2,Grace  -- the open quote swallows Grace's record entirely.
    """
    path = _write(tmp_path, "bad.csv", b'id,name\n1,"Ada Lovelace\n2,Grace\n')
    assert scan_source_shape(path).ends_inside_quote is True


def test_balanced_quotes_are_not_flagged(tmp_path: Path) -> None:
    path = _write(tmp_path, "ok.csv", b'id,name\n1,"Ada Lovelace"\n2,"Grace Hopper"\n')
    shape = scan_source_shape(path)
    assert shape.ends_inside_quote is False
    assert shape.quote_free is False


def test_escaped_quotes_do_not_break_parity(tmp_path: Path) -> None:
    """ "" is the escape form and always balanced; counting it as two would invert the verdict."""
    path = _write(tmp_path, "esc.csv", b'id,quote\n1,"she said ""hello"""\n')
    assert scan_source_shape(path).ends_inside_quote is False


def test_quote_inside_unquoted_value_is_the_known_false_positive(tmp_path: Path) -> None:
    """A lone inch mark reads as an unterminated quote. Documented, and the safer direction.

    Warning about a file that is fine costs a moment; staying silent about a file that lost a
    record costs the customer's data.
    """
    path = _write(tmp_path, "inch.csv", b'id,size\n1,5" pipe\n')
    assert scan_source_shape(path).ends_inside_quote is True


# --- row reconciliation -----------------------------------------------------------------------


def test_quote_free_file_gives_an_exact_row_count(tmp_path: Path) -> None:
    path = _write(tmp_path, "plain.csv", b"id,name\n1,Ada\n2,Grace\n3,Alan\n")
    shape = scan_source_shape(path)
    assert shape.quote_free is True
    assert expected_data_rows(shape, has_header=True) == 3


def test_missing_trailing_newline_still_counts_the_last_row(tmp_path: Path) -> None:
    path = _write(tmp_path, "notrail.csv", b"id,name\n1,Ada\n2,Grace")
    assert expected_data_rows(scan_source_shape(path), has_header=True) == 2


def test_headerless_file_counts_every_line(tmp_path: Path) -> None:
    path = _write(tmp_path, "nohdr.csv", b"1,Ada\n2,Grace\n")
    assert expected_data_rows(scan_source_shape(path), has_header=False) == 2


def test_quoted_file_refuses_to_guess_a_row_count(tmp_path: Path) -> None:
    """A newline may legitimately sit inside a quoted value, so an exact count is unknowable.

    Answering anyway would raise false alarms on correctly-parsed files and teach users to
    ignore the warning that matters.
    """
    path = _write(tmp_path, "multi.csv", b'id,note\n1,"line one\nline two"\n')
    shape = scan_source_shape(path)
    assert shape.quote_free is False
    assert expected_data_rows(shape, has_header=True) is None


def test_row_count_never_goes_negative(tmp_path: Path) -> None:
    path = _write(tmp_path, "hdronly.csv", b"id,name\n")
    assert expected_data_rows(scan_source_shape(path), has_header=True) == 0


# --- chunk-boundary correctness ----------------------------------------------------------------


@pytest.mark.parametrize("padding", [0, 1, 2, 3])
def test_quote_parity_survives_a_chunk_boundary(tmp_path: Path, padding: int) -> None:
    """The scan reads in blocks; a doubled quote straddling a boundary must stay balanced."""
    from importdoctor.infrastructure.parsers import integrity

    body = b"x" * (integrity._SCAN_CHUNK - padding) + b'"" tail\n'
    path = _write(tmp_path, "boundary.csv", b"id\n" + body)
    assert scan_source_shape(path).ends_inside_quote is False


def test_empty_file_has_no_rows_and_no_open_quote(tmp_path: Path) -> None:
    path = _write(tmp_path, "empty.csv", b"")
    shape = scan_source_shape(path)
    assert shape.physical_lines == 0
    assert shape.ends_inside_quote is False
    assert expected_data_rows(shape, has_header=True) == 0


# --- blank lines are not records ----------------------------------------------------------------


def test_trailing_blank_lines_are_not_counted_as_rows(tmp_path: Path) -> None:
    """A file ending in blank lines reported rows as missing. Spreadsheets leave these behind."""
    path = _write(tmp_path, "trail.csv", b"id,name\n1,Ada\n\n\n\n")
    assert expected_data_rows(scan_source_shape(path), has_header=True) == 1


def test_a_blank_line_between_records_is_not_a_row(tmp_path: Path) -> None:
    path = _write(tmp_path, "gap.csv", b"id,name\n1,Ada\n\n2,Grace\n")
    assert expected_data_rows(scan_source_shape(path), has_header=True) == 2


def test_whitespace_only_lines_are_not_rows(tmp_path: Path) -> None:
    path = _write(tmp_path, "ws.csv", b"id,name\n1,Ada\n   \n\t\n2,Grace\n")
    assert expected_data_rows(scan_source_shape(path), has_header=True) == 2


def test_crlf_line_endings_count_correctly(tmp_path: Path) -> None:
    """The carriage return must not make every line look non-blank."""
    path = _write(tmp_path, "crlf.csv", b"id,name\r\n1,Ada\r\n2,Grace\r\n\r\n")
    assert expected_data_rows(scan_source_shape(path), has_header=True) == 2


def test_line_counting_survives_a_chunk_boundary(tmp_path: Path) -> None:
    """A record split across two read blocks must be counted once, not twice or never."""
    from importdoctor.infrastructure.parsers import integrity

    filler = b"".join(b"%d,padding\n" % i for i in range(200_000))
    assert len(filler) > integrity._SCAN_CHUNK * 2
    path = _write(tmp_path, "big.csv", b"id,name\n" + filler)
    assert expected_data_rows(scan_source_shape(path), has_header=True) == 200_000


def test_quote_parity_is_correct_across_many_blocks(tmp_path: Path) -> None:
    """A 2.6 MB public dataset with balanced quotes was reported as ending inside one.

    Collapsing "" per block miscounted the pairs that straddled a block boundary. Parity of the
    raw count is exact, because the escape form contributes two quotes and two never flips it.
    """
    from importdoctor.infrastructure.parsers import integrity

    row = b'0.23,"Ideal","E","SI2",61.5,55,326\n'
    body = row * ((integrity._SCAN_CHUNK * 3) // len(row))
    path = _write(tmp_path, "wide.csv", b'"carat","cut","color","clarity","d","t","p"\n' + body)
    assert path  # file written
    shape = scan_source_shape(path)
    assert shape.ends_inside_quote is False
    assert shape.quote_free is False


def test_escaped_quotes_across_a_block_boundary_stay_balanced(tmp_path: Path) -> None:
    """The exact case the old collapsing logic got wrong."""
    from importdoctor.infrastructure.parsers import integrity

    # Land a "" pair precisely on the boundary between two read blocks.
    filler = b"a" * (integrity._SCAN_CHUNK - 1)
    path = _write(tmp_path, "split.csv", b"id\n" + filler + b'""tail\n')
    assert scan_source_shape(path).ends_inside_quote is False


def test_multibyte_encodings_are_not_measured_by_a_byte_scan() -> None:
    """UTF-16 files raised a false "rows are missing" error.

    A scan that counts b"\n" cannot measure a two-byte encoding; the byte-order mark alone put
    the count out by one on every UTF-16 file tested.
    """
    from importdoctor.infrastructure.parsers.integrity import is_byte_oriented

    assert is_byte_oriented("utf-8") is True
    assert is_byte_oriented("cp1252") is True
    assert is_byte_oriented("latin-1") is True
    assert is_byte_oriented(None) is True
    assert is_byte_oriented("utf-16") is False
    assert is_byte_oriented("utf-16-le") is False
    assert is_byte_oriented("UTF_16_BE") is False
    assert is_byte_oriented("utf-32") is False
