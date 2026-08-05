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
        if Path(path).stat().st_size == 0:
            return ParsePlan(
                columns=[],
                batches=iter(()),
                encoding_used=encoding,
                total_rows=0,
                issues=[empty_input_issue(self.format_id)],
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
        for frame in pd.read_csv(path, **kwargs):
            yield {
                # A short row is padded with NaN; that is an empty cell, not the text "nan".
                name: [
                    None if pd.isna(value) else to_cell_value(value)
                    for value in frame[name].tolist()
                ]
                for name in names
            }
