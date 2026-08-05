"""Tests for encoding/delimiter/header detection heuristics."""

from __future__ import annotations

from importdoctor.infrastructure.parsers import detection


def test_detect_encoding_bom_is_authoritative() -> None:
    encoding, confidence = detection.detect_encoding(b"\xef\xbb\xbfname,age\n")
    assert encoding == "utf-8-sig"
    assert confidence == 1.0


def test_detect_encoding_plain_utf8() -> None:
    encoding, _ = detection.detect_encoding(b"name,age\nalice,30\n")
    assert "utf" in encoding.lower() or encoding == "ascii"


def test_detect_encoding_empty_sample_returns_an_encoding() -> None:
    encoding, confidence = detection.detect_encoding(b"")
    assert isinstance(encoding, str) and encoding
    assert 0.0 <= confidence <= 1.0


def test_detect_delimiter_picks_most_consistent() -> None:
    delimiter, confidence = detection.detect_delimiter("a;b;c\n1;2;3\n4;5;6\n")
    assert delimiter == ";"
    assert confidence > 0.0


def test_detect_delimiter_empty_text() -> None:
    delimiter, confidence = detection.detect_delimiter("")
    assert delimiter == ","
    assert confidence == 0.0


def test_detect_delimiter_single_column_defaults_to_comma() -> None:
    delimiter, _ = detection.detect_delimiter("justonecolumn\nrow1\nrow2\n")
    assert delimiter == ","


def test_detect_has_header_true_for_text_first_row() -> None:
    assert detection.detect_has_header([["name", "age"], ["alice", "30"]]) is True


def test_detect_has_header_false_for_numeric_first_row() -> None:
    assert detection.detect_has_header([["1", "2"], ["3", "4"]]) is False


def test_detect_has_header_empty_defaults_true() -> None:
    assert detection.detect_has_header([]) is True


def test_parse_rows_respects_limit() -> None:
    text = "\n".join(f"a{i},b{i}" for i in range(100))
    rows = detection.parse_rows(text, ",", limit=5)
    assert len(rows) == 5


def test_ascii_sample_widens_to_utf8() -> None:
    """An all-ASCII sample must not pin the file to the ascii codec.

    ``detect_encoding`` only ever sees the first SNIFF_BUDGET_BYTES. Real exports stay ASCII
    for megabytes and then hit an accented name, so committing to "ascii" makes the full read
    raise UnicodeDecodeError. ASCII is a strict subset of UTF-8, so widening is always safe.
    """
    encoding, _ = detection.detect_encoding(b"name,city\nalice,boston\nbob,denver\n")
    assert encoding == "utf-8"


def test_detect_text_columns_flags_leading_zero_identifiers() -> None:
    rows = [["zip", "count"], ["01234", "7"], ["02138", "9"]]
    assert detection.detect_text_columns(rows, has_header=True) == ("zip",)


def test_detect_text_columns_ignores_ordinary_numbers() -> None:
    rows = [["a", "b"], ["1", "2.5"], ["0", "0.5"]]
    assert detection.detect_text_columns(rows, has_header=False) == ()


def test_detect_text_columns_without_rows_is_empty() -> None:
    assert detection.detect_text_columns([], has_header=True) == ()


def test_parse_rows_survives_bare_cr_line_endings() -> None:
    """The module contract is that detection never raises on malformed input."""
    assert detection.parse_rows("a,b\r1,2\r", ",", limit=10) != []


def test_detect_delimiter_survives_unframeable_sample() -> None:
    assert detection.detect_delimiter('a,"unterminated\nb,c\n')[0] in {",", ";", "\t", "|"}
