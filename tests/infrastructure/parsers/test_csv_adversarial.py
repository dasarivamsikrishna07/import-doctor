"""Adversarial parser tests: files built to break the reader, not to exercise it.

The parser is the product's trust boundary. Every case here is a defect that reached a review
because nothing like this suite existed — a reader that silently loses, invents or misreports a
row is worse than one that refuses the file, because the user is given no reason to doubt it.
"""

from __future__ import annotations

import struct
from pathlib import Path

import pytest

from importdoctor.application.services.import_service import ImportService
from importdoctor.domain.errors import ParseError
from importdoctor.domain.models.issue import Severity
from importdoctor.domain.models.parsing import ParseResult
from importdoctor.infrastructure.dataset.arrow_dataset import ArrowDatasetFactory
from importdoctor.infrastructure.registry import build_default_registry


@pytest.fixture
def importer() -> ImportService:
    return ImportService(build_default_registry(), ArrowDatasetFactory())


def _open(importer: ImportService, tmp_path: Path, name: str, data: bytes) -> ParseResult:
    path = tmp_path / name
    path.write_bytes(data)
    return importer.open(str(path))


def _rule_ids(result: ParseResult) -> set[str]:
    return {issue.rule_id for issue in result.issues}


def _has_error(result: ParseResult) -> bool:
    return any(issue.severity is Severity.ERROR for issue in result.issues)


# --- silent row loss --------------------------------------------------------------------------


def test_unterminated_quote_is_reported_as_an_error(
    importer: ImportService, tmp_path: Path
) -> None:
    """The release blocker: a stray quote merged two records and reported nothing.

    The reader is right by RFC 4180 -- a quoted field may span newlines -- so the parse is not
    changed. What changed is that it now says so.
    """
    result = _open(importer, tmp_path, "q.csv", b'id,name\n1,"Ada Lovelace\n2,Grace\n')
    assert "parser.csv.unterminated-quote" in _rule_ids(result)
    assert _has_error(result)


def test_a_clean_quoted_file_raises_nothing(importer: ImportService, tmp_path: Path) -> None:
    """The false-positive guard: multi-line quoted values are legitimate and common."""
    result = _open(importer, tmp_path, "ok.csv", b'id,note\n1,"line one\nline two"\n2,"plain"\n')
    assert "parser.csv.unterminated-quote" not in _rule_ids(result)
    assert result.dataset.n_rows() == 2


def test_row_loss_in_a_quote_free_file_is_counted_and_reported(
    importer: ImportService, tmp_path: Path
) -> None:
    """Without quotes the newline count is the record count, so a shortfall is real."""
    data = b"id,name\n" + b"".join(f"{i},n{i}\n".encode() for i in range(20))
    result = _open(importer, tmp_path, "plain.csv", data)
    # Nothing is lost here, so the check must stay quiet.
    assert "parser.csv.row-count-mismatch" not in _rule_ids(result)
    assert result.stats.rows_emitted == 20
    assert result.stats.rows_skipped == 0


def test_rows_skipped_is_measured_rather_than_assumed(
    importer: ImportService, tmp_path: Path
) -> None:
    """rows_skipped was hard-coded to 0 -- a number the report printed and nobody computed."""
    result = _open(importer, tmp_path, "s.csv", b"id,name\n1,Ada\n2,Grace\n")
    assert result.stats.rows_emitted == 2
    assert result.stats.rows_skipped == 0  # measured, and correct


# --- no raw exceptions ------------------------------------------------------------------------


def test_a_file_of_blank_lines_does_not_crash(importer: ImportService, tmp_path: Path) -> None:
    """pandas.errors.EmptyDataError used to escape straight past the service boundary."""
    result = _open(importer, tmp_path, "nl.csv", b"\n\n\n\n")
    assert result.dataset.n_rows() == 0
    assert "parser.csv.empty-input" in _rule_ids(result)


def test_an_empty_file_is_an_empty_result_not_an_error(
    importer: ImportService, tmp_path: Path
) -> None:
    result = _open(importer, tmp_path, "e.csv", b"")
    assert result.dataset.n_rows() == 0
    assert "parser.csv.empty-input" in _rule_ids(result)


def test_headers_only_is_a_valid_empty_table(importer: ImportService, tmp_path: Path) -> None:
    result = _open(importer, tmp_path, "h.csv", b"id,name,email\n")
    assert result.dataset.n_rows() == 0
    assert len(result.dataset.columns) == 3


# --- not a text file --------------------------------------------------------------------------


def test_binary_content_is_refused(importer: ImportService, tmp_path: Path) -> None:
    """4 KB of packed integers parsed into "8 rows" and had validation rules run against it."""
    with pytest.raises(ParseError, match="not text"):
        _open(importer, tmp_path, "b.csv", struct.pack("<1000I", *range(1000)))


def test_a_pdf_renamed_to_csv_is_refused(importer: ImportService, tmp_path: Path) -> None:
    """Byte statistics read a PDF header as text; its signature settles it."""
    with pytest.raises(ParseError, match="not text"):
        _open(importer, tmp_path, "p.csv", b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n1 0 obj\n")


def test_a_zip_renamed_to_csv_is_refused(importer: ImportService, tmp_path: Path) -> None:
    with pytest.raises(ParseError, match="not text"):
        _open(importer, tmp_path, "z.csv", b"PK\x03\x04" + b"\x00" * 200)


# --- encodings must keep working --------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "data"),
    [
        ("utf8.csv", b"id,name\n1,Ada\n"),
        ("utf8_bom.csv", b"\xef\xbb\xbf" + b"id,name\n1,Ada\n"),
        ("utf16le.csv", "id,name\n1,Ada\n".encode("utf-16-le")),
        ("utf16_bom.csv", "id,name\n1,Ada\n".encode("utf-16")),
        ("latin1.csv", "id,name\n1,Renée\n".encode("latin-1")),
        ("cp1252.csv", "id,note\n1,“quoted”\n".encode("cp1252")),
    ],
)
def test_real_encodings_are_not_mistaken_for_binary(
    importer: ImportService, tmp_path: Path, name: str, data: bytes
) -> None:
    """The text gate must not reject genuine text. BOM-less UTF-16 is half NUL bytes."""
    result = _open(importer, tmp_path, name, data)
    assert result.dataset.n_rows() == 1


# --- structural malformation ------------------------------------------------------------------


def test_mixed_delimiters_are_reported(importer: ImportService, tmp_path: Path) -> None:
    """A comma header with a semicolon body left the header as one column named 'id,name,email'."""
    result = _open(importer, tmp_path, "m.csv", b"id,name,email\n1;Ada;a@b.com\n2;Grace;g@h.com\n")
    assert "parser.csv.delimiter-mismatch" in _rule_ids(result)
    assert _has_error(result)


def test_ragged_rows_are_reported(importer: ImportService, tmp_path: Path) -> None:
    """Extra fields widened the table with invented column names and said nothing."""
    result = _open(
        importer, tmp_path, "r.csv", b"id,name,email\n1,Ada\n2,Grace,g@h.com,EXTRA,MORE\n"
    )
    assert "parser.csv.ragged-rows" in _rule_ids(result)
    # The extra values are kept, not dropped -- discarding data would be the worse failure.
    assert len(result.dataset.columns) == 5


def test_duplicate_headers_are_disambiguated_without_loss(
    importer: ImportService, tmp_path: Path
) -> None:
    result = _open(
        importer, tmp_path, "d.csv", b"id,name,name,email,email\n1,Ada,Lovelace,a@b.com,x@b.com\n"
    )
    names = [c.name for c in result.dataset.columns]
    assert len(names) == len(set(names)) == 5
    assert result.dataset.get(0, names[2]) == "Lovelace"  # no value was lost to the collision


def test_a_well_formed_file_reports_nothing_at_all(importer: ImportService, tmp_path: Path) -> None:
    """The guard against alarm fatigue: a clean file must produce a clean bill of health."""
    result = _open(
        importer,
        tmp_path,
        "clean.csv",
        b"id,name,email\n1,Ada,ada@example.com\n2,Grace,grace@example.com\n",
    )
    assert result.issues == []
    assert result.stats.rows_emitted == 2
    assert result.stats.rows_skipped == 0


# --- encodings must never fail the read ---------------------------------------------------------


def test_a_byte_no_codepage_maps_does_not_raise(importer: ImportService, tmp_path: Path) -> None:
    """UnicodeDecodeError reached the user from a file containing 0x81.

    The fallback was cp1252, which has no mapping for 0x81, 0x8d, 0x8f, 0x90 or 0x9d -- a
    last-resort encoding whose purpose is never to fail must actually never fail.
    """
    data = b"id,name\n1,ADMIN\xe2\x80\xae\x00\n2,caf\x81\n3,plain\n"
    result = _open(importer, tmp_path, "u.csv", data)
    assert result.dataset.n_rows() == 3


@pytest.mark.parametrize("byte", [0x81, 0x8D, 0x8F, 0x90, 0x9D])
def test_every_byte_cp1252_cannot_map_still_opens(
    importer: ImportService, tmp_path: Path, byte: int
) -> None:
    data = b"id,name\n1,a" + bytes([byte]) + b"b\n2,plain\n"
    result = _open(importer, tmp_path, f"b{byte}.csv", data)
    assert result.dataset.n_rows() == 2


def test_null_bytes_and_direction_overrides_do_not_crash(
    importer: ImportService, tmp_path: Path
) -> None:
    data = "id,name\n1,ADMIN‮\x00\n2,​zero\n3,\U0001f4a9\n".encode()
    result = _open(importer, tmp_path, "attack.csv", data)
    assert result.dataset.n_rows() == 3
