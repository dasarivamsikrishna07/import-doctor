"""CSV / TSV parser adapter (pyarrow primary path) — the reference parser.

Subclasses :class:`StreamingParser` so it shares the common lifecycle (chunking, progress,
cancellation, statistics, ``ParseResult``); only the pyarrow-based reading is CSV-specific.
Encoding/dialect/header detection comes from :mod:`importdoctor.infrastructure.parsers.detection`.

NOTE (deferred): the pandas per-row-recovery fallback (``docs/03-engine/09-parsers.md`` §7.2)
is not yet implemented; a malformed row raises ``ParseError`` regardless of ``on_bad_row``.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Iterator
from pathlib import Path

import pyarrow as pa
import pyarrow.csv as pacsv

from importdoctor.constants import SNIFF_BUDGET_BYTES
from importdoctor.domain.errors import ParseError
from importdoctor.domain.models.parsing import SniffResult
from importdoctor.domain.models.session import ParseOptions
from importdoctor.domain.ports import CancellationToken
from importdoctor.infrastructure.dataset.arrow_dataset import to_cell_value
from importdoctor.infrastructure.parsers import detection
from importdoctor.infrastructure.parsers.base import (
    ChunkData,
    ParsePlan,
    StreamingParser,
    column_specs,
    empty_input_issue,
)

_PREVIEW_ROWS = 10
_SNIFF_ROWS = 20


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
            format_id="csv", encoding=encoding, delimiter=delimiter, has_header=has_header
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
        if options.encoding and options.delimiter and options.has_header is not None:
            return options
        sniffed = self.sniff(path).options
        return dataclasses.replace(
            options,
            encoding=options.encoding or sniffed.encoding,
            delimiter=options.delimiter or sniffed.delimiter,
            has_header=options.has_header if options.has_header is not None else sniffed.has_header,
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
        reader = self._open(path, options, encoding)
        names = list(reader.schema.names)
        return ParsePlan(
            columns=column_specs(names),
            batches=self._batches(reader, names),
            encoding_used=encoding,
        )

    def _open(self, path: str, options: ParseOptions, encoding: str) -> pacsv.CSVStreamingReader:
        read_options = pacsv.ReadOptions(
            encoding=encoding,
            skip_rows=options.skip_rows,
            autogenerate_column_names=options.has_header is False,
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

    def _batches(self, reader: pacsv.CSVStreamingReader, names: list[str]) -> Iterator[ChunkData]:
        while True:
            try:
                batch = reader.read_next_batch()
            except StopIteration:
                return
            except pa.ArrowInvalid as exc:  # pragma: no cover - pyarrow validates at open()
                raise ParseError(
                    "The file contains a malformed row that could not be read.",
                    detail=str(exc),
                ) from exc
            yield {
                name: [to_cell_value(value) for value in batch.column(i).to_pylist()]
                for i, name in enumerate(names)
            }
