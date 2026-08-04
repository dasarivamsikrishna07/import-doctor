"""XLS parser adapter (legacy Excel / BIFF via xlrd).

Subclasses :class:`StreamingParser`; only the xlrd-based reading is XLS-specific. See
``docs/03-engine/09-parsers.md`` §7.4.

xlrd parses the whole sheet structure up front, which the format bounds for us: ``.xls`` is
capped at 65,536 rows x 256 columns, so a worst-case workbook stays well inside the memory
budget. Rows are still handed downstream in ``chunk_rows`` batches so the shared lifecycle —
progress, cancellation, chunked sink writes — behaves exactly as it does for every other format.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Iterator
from typing import Any

import xlrd

from importdoctor.domain.errors import ParseError
from importdoctor.domain.models.issue import Issue, Location, LocationScope, Severity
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
    dedupe_names,
    empty_input_issue,
    looks_like_header,
)

_PREVIEW_ROWS = 10

# xlrd cell type codes (xlrd.XL_CELL_*), spelled out so the mapping is readable.
_EMPTY = 0
_TEXT = 1
_NUMBER = 2
_DATE = 3
_BOOLEAN = 4
_ERROR = 5
_BLANK = 6


class XlsParser(StreamingParser):
    """Parser for legacy Excel workbooks (.xls)."""

    format_id = "xls"
    extensions = frozenset({"xls"})

    def sniff(self, path: str) -> SniffResult:
        workbook = self._load(path)
        try:
            sheet_names = list(workbook.sheet_names())
            sheet = self._select_sheet(workbook, None)
            preview: list[tuple[str, ...]] = []
            for index in range(min(_PREVIEW_ROWS, sheet.nrows)):
                preview.append(tuple(_display(cell) for cell in sheet.row(index)))
        finally:
            workbook.release_resources()
        options = ParseOptions(
            format_id="xls",
            sheet=sheet.name,
            has_header=looks_like_header(preview),
            encoding=None,
        )
        return SniffResult(
            format_id="xls",
            confidence=0.95,
            options=options,
            detected_encoding=None,
            encoding_confidence=0.0,
            sample_preview=tuple(preview),
            notes=(f"sheets: {', '.join(sheet_names)}", f"active sheet: {sheet.name}"),
        )

    def _resolve(self, path: str, options: ParseOptions) -> ParseOptions:
        if options.sheet is not None and options.has_header is not None:
            return options
        sniffed = self.sniff(path).options
        return dataclasses.replace(
            options,
            sheet=options.sheet if options.sheet is not None else sniffed.sheet,
            has_header=(
                options.has_header if options.has_header is not None else sniffed.has_header
            ),
        )

    def _read(self, path: str, options: ParseOptions, token: CancellationToken) -> ParsePlan:
        workbook = self._load(path)
        sheet = self._select_sheet(workbook, options.sheet)
        has_header = options.has_header is not False
        first_row = options.skip_rows

        if sheet.nrows <= first_row:
            workbook.release_resources()
            return ParsePlan(
                columns=[],
                batches=iter(()),
                encoding_used="binary",
                total_rows=0,
                issues=[empty_input_issue(self.format_id)],
            )

        if has_header:
            names = dedupe_names([_display(cell) for cell in sheet.row(first_row)])
            data_start = first_row + 1
        else:
            names = dedupe_names([f"f{i}" for i in range(sheet.ncols)])
            data_start = first_row

        issues: list[Issue] = []
        return ParsePlan(
            columns=column_specs(names),
            batches=self._batches(workbook, sheet, names, data_start, options, issues),
            encoding_used="binary",
            total_rows=max(0, sheet.nrows - data_start),
            issues=issues,
        )

    def _batches(
        self,
        workbook: Any,
        sheet: Any,
        names: list[str],
        data_start: int,
        options: ParseOptions,
        issues: list[Issue],
    ) -> Iterator[ChunkData]:
        datemode = workbook.datemode
        seen_error = False
        try:
            buffer: list[list[CellValue]] = []
            for row_index in range(data_start, sheet.nrows):
                row = sheet.row(row_index)
                values: list[CellValue] = []
                for col in range(len(names)):
                    cell = row[col] if col < len(row) else None
                    value, is_error = _cell_value(cell, datemode)
                    if is_error and not seen_error:
                        seen_error = True
                        issues.append(_error_cell_issue())
                    values.append(value)
                buffer.append(values)
                if len(buffer) >= options.chunk_rows:
                    yield _to_chunk(buffer, names)
                    buffer = []
            if buffer:
                yield _to_chunk(buffer, names)
        finally:
            workbook.release_resources()

    def _load(self, path: str) -> Any:
        try:
            return xlrd.open_workbook(path, on_demand=True, formatting_info=False)
        except Exception as exc:  # xlrd raises several unrelated types for bad/corrupt files
            raise ParseError(
                "The file could not be opened as a legacy Excel workbook.", detail=str(exc)
            ) from exc

    def _select_sheet(self, workbook: Any, sheet: str | int | None) -> Any:
        try:
            if isinstance(sheet, int):
                return workbook.sheet_by_index(sheet)
            if isinstance(sheet, str):
                return workbook.sheet_by_name(sheet)
            for candidate in workbook.sheets():
                # xlrd visibility: 0 = visible, 1 = hidden, 2 = "very hidden".
                if getattr(candidate, "visibility", 0) == 0:
                    return candidate
            return workbook.sheet_by_index(0)
        except Exception as exc:
            raise ParseError(
                "That sheet could not be found in the workbook.",
                detail=f"{sheet!r}: {exc}",
            ) from exc


def _cell_value(cell: Any, datemode: int) -> tuple[CellValue, bool]:
    """Map an xlrd cell to a ``CellValue``; the flag marks Excel error cells (``#REF!``)."""
    if cell is None or cell.ctype in (_EMPTY, _BLANK):
        return None, False
    if cell.ctype == _ERROR:
        return None, True
    if cell.ctype == _DATE:
        try:
            # Dates are canonically strings in the domain's CellValue set, exactly as the
            # XLSX adapter records them — keep the two Excel paths indistinguishable.
            return to_cell_value(xlrd.xldate_as_datetime(cell.value, datemode)), False
        except (ValueError, OverflowError):
            # Out-of-range serial dates exist in the wild; keep the raw number rather than fail.
            return to_cell_value(cell.value), False
    if cell.ctype == _BOOLEAN:
        return bool(cell.value), False
    if cell.ctype == _NUMBER:
        return to_cell_value(cell.value), False
    return to_cell_value(cell.value), False


def _display(cell: Any) -> str:
    if cell is None or cell.ctype in (_EMPTY, _BLANK):
        return ""
    return str(cell.value)


def _to_chunk(rows: list[list[CellValue]], names: list[str]) -> ChunkData:
    data: dict[str, list[CellValue]] = {name: [] for name in names}
    for row in rows:
        for i, name in enumerate(names):
            data[name].append(row[i])
    return data


def _error_cell_issue() -> Issue:
    return Issue(
        rule_id="parser.xls.error-cell",
        severity=Severity.WARNING,
        message="Some cells held an Excel error (such as #REF!) and were imported as empty.",
        location=Location(LocationScope.DATASET),
    )
