"""CSV / TSV parser adapter (pyarrow primary path) — the reference parser.

Subclasses :class:`StreamingParser` so it shares the common lifecycle (chunking, progress,
cancellation, statistics, ``ParseResult``); only the pyarrow-based reading is CSV-specific.
Encoding/dialect/header detection comes from :mod:`importdoctor.infrastructure.parsers.detection`.

When pyarrow rejects the input mid-stream — a ragged row, or a column it inferred as null from
an all-empty first block that turns out to hold values later — reading falls back to pandas
(``docs/03-engine/09-parsers.md`` §7.2) rather than refusing the file. Per §9 a recoverable
problem becomes an ``Issue`` on a usable ``ParseResult``: the product's job is to show and fix
dirty data, not to reject it.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Iterator
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.csv as pacsv
from pandas.errors import EmptyDataError as PandasEmptyDataError
from pandas.errors import ParserError as PandasParserError

from importdoctor.constants import SNIFF_BUDGET_BYTES
from importdoctor.domain.errors import ParseError
from importdoctor.domain.models.issue import Issue, Location, LocationScope, Severity
from importdoctor.domain.models.parsing import SniffResult
from importdoctor.domain.models.session import BadRowPolicy, ParseOptions
from importdoctor.domain.ports import CancellationToken
from importdoctor.infrastructure.dataset.arrow_dataset import to_cell_value
from importdoctor.infrastructure.parsers import detection
from importdoctor.infrastructure.parsers.base import (
    ChunkData,
    ParsePlan,
    StreamingParser,
    column_specs,
    dedupe_names,
    empty_input_issue,
)
from importdoctor.infrastructure.parsers.integrity import (
    expected_data_rows,
    is_byte_oriented,
    scan_source_shape,
)

_PREVIEW_ROWS = 10
_SNIFF_ROWS = 20

#: Bytes pyarrow reads per block. It infers column types from the first block alone, so this
#: also sets how much of a file the type guess is based on. Stated explicitly rather than left
#: to pyarrow's default so the behaviour is visible and testable.
BLOCK_SIZE_BYTES = 1 << 20


def _fallback_issue() -> Issue:
    return Issue(
        rule_id="parser.csv.fallback-engaged",
        severity=Severity.WARNING,
        message="This file needed a more forgiving reader; its columns were read as text.",
        location=Location(LocationScope.DATASET),
    )


def _unterminated_quote_issue() -> Issue:
    """The file ends with a quoted field still open.

    Severity ERROR: by RFC 4180 the reader is right to swallow the following lines into one
    value, which means records are missing from the grid without anything else looking wrong.
    """
    return Issue(
        rule_id="parser.csv.unterminated-quote",
        severity=Severity.ERROR,
        message=(
            "This file ends inside a quoted value, so a quotation mark is probably missing. "
            "Everything after it was read as one value and rows may have been merged — check "
            "the row count against your file before using this data."
        ),
        location=Location(LocationScope.DATASET),
    )


def _ragged_widening_issue(declared: int, actual: int) -> Issue:
    """Rows carried more fields than the header names, so extra columns were invented."""
    return Issue(
        rule_id="parser.csv.ragged-rows",
        severity=Severity.WARNING,
        message=(
            f"The header names {declared} column(s) but some rows carry up to {actual}. The "
            f"extra values were kept in columns named column_{declared + 1} onwards rather than "
            f"discarded; check whether a separator appears inside an unquoted value."
        ),
        location=Location(LocationScope.DATASET),
    )


def _delimiter_mismatch_issue(delimiter: str, header_width: int, body_width: int) -> Issue:
    """The chosen delimiter frames the body but not the header row (or the reverse)."""
    return Issue(
        rule_id="parser.csv.delimiter-mismatch",
        severity=Severity.ERROR,
        message=(
            f"The header row and the data rows do not use the same separator. Reading with "
            f"{delimiter!r} splits the header into {header_width} column(s) but the data into "
            f"{body_width}. Column names are unreliable — reopen with the correct separator "
            f"using File → Reopen with import options."
        ),
        location=Location(LocationScope.DATASET),
    )


def _row_count_issue(expected: int, emitted: int) -> Issue:
    """The file held more records than were read out of it."""
    lost = expected - emitted
    return Issue(
        rule_id="parser.csv.row-count-mismatch",
        severity=Severity.ERROR,
        message=(
            f"This file appears to hold {expected:,} rows but {emitted:,} were read — "
            f"{lost:,} row(s) are missing. Do not use this data until the cause is found."
        ),
        location=Location(LocationScope.DATASET),
    )


def _encoding_override_issue(attempted: str) -> Issue:
    """The detected encoding could not decode the whole file, so the read was retried."""
    return Issue(
        rule_id="parser.csv.encoding-fallback",
        severity=Severity.WARNING,
        message=(
            f"Some characters could not be read as {attempted}, so the file was re-read as "
            "Latin-1. Accented characters may show incorrectly — if so, reopen with the correct "
            "encoding using File → Reopen with import options."
        ),
        location=Location(LocationScope.DATASET),
    )


#: Maps every byte value, so a read with it can never raise. The last resort when a detected
#: encoding turns out not to cover the whole file.
_TOTAL_ENCODING = "latin-1"


def _has_no_content(path: str) -> bool:
    """Whether the file holds nothing a reader could turn into rows.

    An empty file and a file of blank lines are the same thing to a user, and neither should
    reach a reader that will raise on them.
    """
    if Path(path).stat().st_size == 0:
        return True
    with Path(path).open("rb") as handle:
        head = handle.read(SNIFF_BUDGET_BYTES)
    return head.strip(b"\r\n \t\x00") == b"" and len(head) < SNIFF_BUDGET_BYTES


def _chunk_len(chunk: ChunkData) -> int:
    """Row count of a column-wise chunk (0 when it has no columns)."""
    for values in chunk.values():
        return len(values)
    return 0


class CsvParser(StreamingParser):
    """Parser for comma/tab/semicolon/pipe-delimited text files."""

    format_id = "csv"
    extensions = frozenset({"csv", "tsv", "txt", "tab"})

    def sniff(self, path: str) -> SniffResult:
        # Read only the sniff budget: read_bytes()[:N] pulls the whole file into memory first,
        # which costs the file's full size in RSS before parsing even starts (rule 12).
        with Path(path).open("rb") as handle:
            sample = handle.read(SNIFF_BUDGET_BYTES)
        encoding, encoding_confidence = detection.detect_encoding(sample)
        text = sample.decode(encoding, errors="replace")
        delimiter, delimiter_confidence = detection.detect_delimiter(text)
        rows = detection.parse_rows(text, delimiter, limit=_SNIFF_ROWS)
        has_header = detection.detect_has_header(rows)
        options = ParseOptions(
            format_id="csv",
            encoding=encoding,
            delimiter=delimiter,
            has_header=has_header,
            treat_as_text_columns=detection.detect_text_columns(rows, has_header),
        )
        return SniffResult(
            format_id="csv",
            confidence=max(delimiter_confidence, 0.5),
            options=options,
            detected_encoding=encoding,
            encoding_confidence=encoding_confidence,
            sample_preview=tuple(tuple(row) for row in rows[:_PREVIEW_ROWS]),
            notes=(f"delimiter {delimiter!r} detected", f"encoding {encoding} detected"),
        )

    def _resolve(self, path: str, options: ParseOptions) -> ParseOptions:
        if (
            options.encoding
            and options.delimiter
            and options.has_header is not None
            and options.treat_as_text_columns
        ):
            return options
        sniffed = self.sniff(path).options
        return dataclasses.replace(
            options,
            encoding=options.encoding or sniffed.encoding,
            delimiter=options.delimiter or sniffed.delimiter,
            has_header=options.has_header if options.has_header is not None else sniffed.has_header,
            treat_as_text_columns=(options.treat_as_text_columns or sniffed.treat_as_text_columns),
        )

    def _read(self, path: str, options: ParseOptions, token: CancellationToken) -> ParsePlan:
        encoding = options.encoding or "utf-8"
        # A size check alone missed a file of nothing but blank lines: non-zero bytes, no
        # parseable content, and pandas raised EmptyDataError straight past the service boundary.
        # "Has no content" is the question worth asking, not "has no bytes".
        if _has_no_content(path):
            return ParsePlan(
                columns=[],
                batches=iter(()),
                encoding_used=encoding,
                total_rows=0,
                issues=[empty_input_issue(self.format_id)],
            )
        with Path(path).open("rb") as handle:
            head = handle.read(SNIFF_BUDGET_BYTES)
        if not detection.looks_like_text(head):
            raise ParseError(
                "This file is not text, so it cannot be read as CSV. "
                "Check that the right file was chosen.",
                detail=f"{path}: binary content in the first {len(head):,} bytes",
            )
        issues: list[Issue] = []
        try:
            reader = self._open(path, options, encoding)
        except ParseError:
            # pyarrow refused the file outright — a ragged row inside its first block, which is
            # every ragged small file. Recovery still applies (spec §9); only FAIL refuses.
            if options.on_bad_row is BadRowPolicy.FAIL:
                raise
            names = dedupe_names(self._header_names(path, options, encoding))
            issues.append(_fallback_issue())
            declared = self._declared_width(path, options, encoding)
            if declared and len(names) > declared:
                # The widest row won, so columns exist that the header never named and every
                # other row is padded to reach them. Defensible — dropping the extra values
                # would be worse — but the user has to be told their file is not rectangular.
                issues.append(_ragged_widening_issue(declared, len(names)))
            return ParsePlan(
                columns=column_specs(names),
                batches=self._pandas_batches(path, options, encoding, names, 0, issues),
                encoding_used=encoding,
                issues=issues,
            )
        names = dedupe_names([str(name) for name in reader.schema.names])
        return ParsePlan(
            columns=column_specs(names),
            batches=self._batches(path, options, encoding, reader, names, issues),
            encoding_used=encoding,
            issues=issues,
        )

    def _verify(
        self, path: str, options: ParseOptions, rows_emitted: int
    ) -> tuple[list[Issue], int]:
        """Reconcile the rows handed back against the bytes on disk.

        Two independent checks. An odd number of unescaped quotes means the file ends with a
        field still open, which merges every following line into one value — correct per the
        format, catastrophic for the user. And when a file contains no quotes at all, its
        newline count *is* its record count, so any shortfall is real row loss rather than a
        multi-line value being counted twice.
        """
        if Path(path).stat().st_size == 0:
            return [], 0
        shape = scan_source_shape(path, options.quote_char or '"')
        issues: list[Issue] = []
        if shape.ends_inside_quote:
            issues.append(_unterminated_quote_issue())
        mismatch = self._delimiter_disagreement(path, options)
        if mismatch is not None:
            issues.append(mismatch)
        # A byte-level scan cannot measure a multi-byte encoding, so no count is claimed for
        # one rather than a wrong one being reported.
        expected = (
            expected_data_rows(shape, has_header=options.has_header is not False)
            if is_byte_oriented(options.encoding)
            else None
        )
        skipped = 0
        if expected is not None and expected > rows_emitted:
            skipped = expected - rows_emitted
            issues.append(_row_count_issue(expected, rows_emitted))
        return issues, skipped

    def _declared_width(self, path: str, options: ParseOptions, encoding: str) -> int:
        """How many columns the header row names (0 when there is no header)."""
        if options.has_header is False:
            return 0
        with Path(path).open("rb") as handle:
            sample = handle.read(SNIFF_BUDGET_BYTES)
        text = sample.decode(encoding, errors="replace")
        rows = detection.parse_rows(text, options.delimiter or ",", limit=1)
        return len(rows[0]) if rows else 0

    def _delimiter_disagreement(self, path: str, options: ParseOptions) -> Issue | None:
        """Whether the header row and the data rows disagree about the separator.

        A file whose header is comma-separated and whose body is semicolon-separated parses
        without complaint: the winning delimiter frames the body, and the entire header collapses
        into one column *named* ``id,name,email``. The values survive, the schema is nonsense,
        and nothing said so.
        """
        if options.has_header is False:
            return None
        delimiter = options.delimiter or ","
        with Path(path).open("rb") as handle:
            sample = handle.read(SNIFF_BUDGET_BYTES)
        text = sample.decode(options.encoding or "utf-8", errors="replace")
        rows = detection.parse_rows(text, delimiter, limit=_SNIFF_ROWS)
        if len(rows) < 2:
            return None
        header_width = len(rows[0])
        body_widths = [len(row) for row in rows[1:] if row]
        if not body_widths:
            return None
        modal_body = max(set(body_widths), key=body_widths.count)
        # One column against several is a separator disagreement, not ragged data: a header that
        # genuinely has one column would leave the body with one too.
        if header_width == 1 and modal_body > 1:
            return _delimiter_mismatch_issue(delimiter, header_width, modal_body)
        return None

    def _header_names(self, path: str, options: ParseOptions, encoding: str) -> list[str]:
        """Column names for a file pyarrow would not open, taken from the widest sample row.

        A ragged file has no single authoritative width, so the widest row wins: narrower rows
        are padded rather than having their trailing values dropped.
        """
        with Path(path).open("rb") as handle:
            sample = handle.read(SNIFF_BUDGET_BYTES)
        text = sample.decode(encoding, errors="replace")
        rows = detection.parse_rows(text, options.delimiter or ",", limit=_SNIFF_ROWS)
        if not rows:
            return []
        width = max(len(row) for row in rows)
        if options.has_header is False:
            return [f"f{i}" for i in range(width)]
        header = list(rows[0])
        header.extend("" for _ in range(width - len(header)))
        return header

    def _open(self, path: str, options: ParseOptions, encoding: str) -> pacsv.CSVStreamingReader:
        read_options = pacsv.ReadOptions(
            encoding=encoding,
            skip_rows=options.skip_rows,
            autogenerate_column_names=options.has_header is False,
            block_size=BLOCK_SIZE_BYTES,
        )
        parse_options = pacsv.ParseOptions(
            delimiter=options.delimiter or ",",
            quote_char=options.quote_char or '"',
            double_quote=options.doublequote,
            escape_char=options.escape_char or False,
            newlines_in_values=True,
        )
        convert_options = pacsv.ConvertOptions(
            null_values=list(options.null_tokens),
            strings_can_be_null=True,
            column_types={name: pa.string() for name in options.treat_as_text_columns},
        )
        try:
            return pacsv.open_csv(
                path,
                read_options=read_options,
                parse_options=parse_options,
                convert_options=convert_options,
            )
        except pa.ArrowInvalid as exc:
            raise ParseError(
                "The file could not be read as CSV. Check the delimiter and encoding.",
                detail=str(exc),
            ) from exc

    def _batches(
        self,
        path: str,
        options: ParseOptions,
        encoding: str,
        reader: pacsv.CSVStreamingReader,
        names: list[str],
        issues: list[Issue],
    ) -> Iterator[ChunkData]:
        """Stream pyarrow batches, handing off to pandas if pyarrow rejects the input.

        pyarrow infers column types from the first block only, so a column that is empty early
        and populated later raises mid-stream — the file is fine, the inference is not. Rather
        than refuse it (spec §9), continue from the row we reached using pandas with everything
        read as text.
        """
        emitted = 0
        try:
            while True:
                try:
                    batch = reader.read_next_batch()
                except StopIteration:
                    return
                emitted += batch.num_rows
                yield {
                    name: [to_cell_value(value) for value in batch.column(i).to_pylist()]
                    for i, name in enumerate(names)
                }
        except UnicodeDecodeError:
            # The detected encoding does not cover the whole file. Re-read what is left with an
            # encoding that maps every byte instead of letting the decode error reach the user.
            issues.append(_encoding_override_issue(encoding))
            yield from self._pandas_batches(path, options, _TOTAL_ENCODING, names, emitted, issues)
        except pa.ArrowInvalid as exc:
            if options.on_bad_row is BadRowPolicy.FAIL:
                raise ParseError(
                    "The file contains a row that could not be read.",
                    detail=str(exc),
                ) from exc
            issues.append(_fallback_issue())
            yield from self._pandas_batches(path, options, encoding, names, emitted, issues)

    def _pandas_batches(
        self,
        path: str,
        options: ParseOptions,
        encoding: str,
        names: list[str],
        already_emitted: int,
        issues: list[Issue],
    ) -> Iterator[ChunkData]:
        """Resume the read with pandas, skipping the rows pyarrow already delivered.

        Two tiers: the fast C engine first, and only if *that* trips over a ragged row does the
        slower python engine take over, which is the one that can report a bad line's number.
        """
        if options.on_bad_row is BadRowPolicy.SKIP:
            yield from self._read_with_pandas(
                path, options, encoding, names, already_emitted, on_bad_lines="skip"
            )
            return

        # RECORD_ISSUE: try the fast C engine first and only pay for the python engine — the
        # only one that can hand us the offending line — if a ragged row actually shows up.
        emitted = already_emitted
        try:
            for chunk in self._read_with_pandas(
                path, options, encoding, names, emitted, on_bad_lines="error"
            ):
                emitted += _chunk_len(chunk)
                yield chunk
            return
        except PandasParserError as exc:
            if options.on_bad_row is BadRowPolicy.FAIL:
                raise ParseError(
                    "The file contains a row that could not be read.",
                    detail=str(exc),
                ) from exc

        def record_bad_row(bad: list[str]) -> None:
            issues.append(
                Issue(
                    rule_id="parser.csv.malformed-row",
                    severity=Severity.WARNING,
                    message=(
                        f"A row had {len(bad)} fields and could not be lined up; it was skipped."
                    ),
                    location=Location(LocationScope.DATASET),
                )
            )

        yield from self._read_with_pandas(
            path, options, encoding, names, emitted, on_bad_lines=record_bad_row
        )

    def _read_with_pandas(
        self,
        path: str,
        options: ParseOptions,
        encoding: str,
        names: list[str],
        skip_data_rows: int,
        *,
        on_bad_lines: object,
    ) -> Iterator[ChunkData]:
        """Yield column-wise chunks from ``pandas.read_csv``, everything read as text."""
        kwargs: dict[str, object] = {
            "encoding": encoding,
            "sep": options.delimiter or ",",
            "quotechar": options.quote_char or '"',
            "doublequote": options.doublequote,
            "escapechar": options.escape_char or None,
            "dtype": str,
            "keep_default_na": False,
            "na_values": list(options.null_tokens),
            "chunksize": options.chunk_rows,
            "names": names,
            "header": None,
            # pyarrow already consumed the header plus ``skip_data_rows`` data rows.
            "skiprows": (1 if options.has_header is not False else 0) + skip_data_rows,
            "on_bad_lines": on_bad_lines,
        }
        if callable(on_bad_lines):
            kwargs["engine"] = "python"  # required for a callable bad-line handler
        try:
            frames = pd.read_csv(path, **kwargs)
        except PandasEmptyDataError:
            # Nothing left to read once the header and any already-emitted rows are skipped.
            # That is an empty result, not a failure, and must not escape as a pandas type
            # (rule 14: no raw third-party exceptions past the service boundary).
            return
        except UnicodeDecodeError:
            # Detection is a sample-based guess and the sample can be unrepresentative. Rather
            # than fail the file, re-read it with an encoding that maps every byte.
            kwargs["encoding"] = _TOTAL_ENCODING
            frames = pd.read_csv(path, **kwargs)
        for frame in frames:
            yield {
                # A short row is padded with NaN; that is an empty cell, not the text "nan".
                name: [
                    None if pd.isna(value) else to_cell_value(value)
                    for value in frame[name].tolist()
                ]
                for name in names
            }
