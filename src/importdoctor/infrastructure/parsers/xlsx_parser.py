"""XLSX parser adapter (openpyxl read-only streaming).

Subclasses :class:`StreamingParser`; only the openpyxl-based reading is XLSX-specific.
Supports multiple/hidden sheets, sheet selection, large workbooks (row streaming), cell
types/dates, and header detection. See ``docs/03-engine/09-parsers.md`` §7.3.

NOTE (deferred): merged-cell propagation and formula-vs-value modes beyond openpyxl's
``data_only`` cached values are documented future enhancements.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Iterator
from typing import Any

import openpyxl

from importdoctor.domain.errors import ParseError
from importdoctor.domain.models.parsing import SniffResult
from importdoctor.domain.models.session import ParseOptions
from importdoctor.domain.ports import CancellationToken
from importdoctor.domain.types import CellValue
from importdoctor.infrastructure.dataset.arrow_dataset import to_cell_value
from importdoctor.infrastructure.parsers.base import (
    ChunkData,
    ParsePlan,
    StreamingParser,
    column_specs,
    empty_input_issue,
)

_PREVIEW_ROWS = 10


class XlsxParser(StreamingParser):
    """Parser for modern Excel workbooks (.xlsx/.xlsm)."""

    format_id = "xlsx"
    extensions = frozenset({"xlsx", "xlsm"})

    def sniff(self, path: str) -> SniffResult:
        workbook = self._load(path)
        try:
            sheet_names = list(workbook.sheetnames)
            worksheet = self._select_sheet(workbook, None)
            preview_rows = []
            for index, row in enumerate(worksheet.iter_rows(values_only=True)):
                if index >= _PREVIEW_ROWS:
                    break
                preview_rows.append(tuple("" if v is None else str(v) for v in row))
        finally:
            workbook.close()
        has_header = _looks_like_header(preview_rows)
        options = ParseOptions(
            format_id="xlsx", sheet=worksheet.title, has_header=has_header, encoding=None
        )
        return SniffResult(
            format_id="xlsx",
            confidence=0.95,
            options=options,
            detected_encoding=None,
            encoding_confidence=0.0,
            sample_preview=tuple(preview_rows),
            notes=(f"sheets: {', '.join(sheet_names)}", f"active sheet: {worksheet.title}"),
        )

    def _resolve(self, path: str, options: ParseOptions) -> ParseOptions:
        if options.sheet is not None and options.has_header is not None:
            return options
        sniffed = self.sniff(path).options
        return dataclasses.replace(
            options,
            sheet=options.sheet if options.sheet is not None else sniffed.sheet,
            has_header=options.has_header if options.has_header is not None else sniffed.has_header,
        )

    def _read(self, path: str, options: ParseOptions, token: CancellationToken) -> ParsePlan:
        workbook = self._load(path)
        worksheet = self._select_sheet(workbook, options.sheet)
        row_iter = worksheet.iter_rows(values_only=True)
        for _ in range(options.skip_rows):
            next(row_iter, None)

        has_header = options.has_header is not False
        try:
            first = next(row_iter)
        except StopIteration:
            workbook.close()
            return ParsePlan(
                columns=[],
                batches=iter(()),
                encoding_used="binary",
                total_rows=0,
                issues=[empty_input_issue(self.format_id)],
            )

        if has_header:
            names = _dedupe([("" if c is None else str(c)) for c in first])
            data_start: tuple[Any, ...] | None = None
        else:
            names = _dedupe([f"f{i}" for i in range(len(first))])
            data_start = first

        total = _row_count(worksheet, options.skip_rows, has_header)
        batches = self._batches(workbook, row_iter, names, data_start, options.chunk_rows)
        return ParsePlan(
            columns=column_specs(names), batches=batches, encoding_used="binary", total_rows=total
        )

    def _batches(
        self,
        workbook: Any,
        row_iter: Iterator[tuple[Any, ...]],
        names: list[str],
        data_start: tuple[Any, ...] | None,
        chunk_rows: int,
    ) -> Iterator[ChunkData]:
        try:
            buffer: list[tuple[Any, ...]] = []
            if data_start is not None:
                buffer.append(data_start)
            for row in row_iter:
                buffer.append(row)
                if len(buffer) >= chunk_rows:
                    yield _to_chunk(buffer, names)
                    buffer = []
            if buffer:
                yield _to_chunk(buffer, names)
        finally:
            workbook.close()

    def _load(self, path: str) -> Any:
        try:
            return openpyxl.load_workbook(path, read_only=True, data_only=True)
        except Exception as exc:  # openpyxl raises various errors for bad/corrupt files
            raise ParseError(
                "The file could not be opened as an Excel workbook.", detail=str(exc)
            ) from exc

    def _select_sheet(self, workbook: Any, sheet: str | int | None) -> Any:
        if isinstance(sheet, int):
            return workbook.worksheets[sheet]
        if isinstance(sheet, str):
            return workbook[sheet]
        for worksheet in workbook.worksheets:
            if getattr(worksheet, "sheet_state", "visible") == "visible":
                return worksheet
        return workbook.worksheets[0]


def _to_chunk(rows: list[tuple[Any, ...]], names: list[str]) -> ChunkData:
    data: dict[str, list[CellValue]] = {name: [] for name in names}
    for row in rows:
        for i, name in enumerate(names):
            value = row[i] if i < len(row) else None  # pragma: no cover - openpyxl pads rows
            data[name].append(to_cell_value(value))
    return data


def _dedupe(names: list[str]) -> list[str]:
    out: list[str] = []
    counts: dict[str, int] = {}
    for i, raw in enumerate(names):
        name = raw or f"column_{i + 1}"
        if name in counts:
            counts[name] += 1
            name = f"{name}_{counts[name]}"
        else:
            counts[name] = 1
        out.append(name)
    return out


def _looks_like_header(rows: list[tuple[str, ...]]) -> bool:
    if not rows:
        return True
    return not any(_numeric(cell) for cell in rows[0])


def _numeric(value: str) -> bool:
    candidate = value.strip().replace(",", "")
    if not candidate:
        return False
    try:
        float(candidate)
    except ValueError:
        return False
    return True


def _row_count(worksheet: Any, skip_rows: int, has_header: bool) -> int | None:
    max_row = worksheet.max_row
    if not max_row:
        return None
    return max(0, int(max_row) - skip_rows - (1 if has_header else 0))
