"""XLSX exporter (openpyxl write-only streaming, typed cells, formula-injection-safe)."""

from __future__ import annotations

from pathlib import Path

import openpyxl

from importdoctor.domain.errors import ExportError, OperationCancelled
from importdoctor.domain.models.dataset import Dataset
from importdoctor.domain.models.export import ExportOptions, ExportResult, ExportStats
from importdoctor.domain.ports import CancellationToken, ProgressFn
from importdoctor.infrastructure.exporters._common import (
    AtomicWriter,
    iter_rows,
    resolve_columns,
    sanitize_formula,
)

_EXCEL_MAX_ROWS = 1_048_576


class XlsxExporter:
    """Exports a dataset to a single-sheet XLSX workbook."""

    @property
    def format_id(self) -> str:
        return "xlsx"

    @property
    def extensions(self) -> frozenset[str]:
        return frozenset({"xlsx"})

    @property
    def default_extension(self) -> str:
        return "xlsx"

    def supports(self, options: ExportOptions) -> bool:
        return options.format_id == "xlsx"

    def export(
        self,
        dataset: Dataset,
        path: str,
        options: ExportOptions,
        token: CancellationToken,
        on_progress: ProgressFn | None = None,
    ) -> ExportResult:
        columns = resolve_columns(dataset, options)
        total = dataset.n_rows()
        if total + (1 if options.include_header else 0) > _EXCEL_MAX_ROWS:
            raise ExportError(
                "The data exceeds Excel's row limit. Export to CSV instead.",
                detail=f"{total} rows > {_EXCEL_MAX_ROWS}",
            )
        # Materialize all rows BEFORE creating the (write-only) workbook so a cancellation
        # never abandons openpyxl's streaming generators (which warn on GC).
        rows = list(iter_rows(dataset, columns, options.chunk_rows))
        if token.is_cancelled():
            raise OperationCancelled("Export was cancelled.")

        workbook = openpyxl.Workbook(write_only=True)
        sheet = workbook.create_sheet(title=options.sheet_name)
        if options.include_header and options.freeze_header:
            sheet.freeze_panes = "A2"
        if options.include_header:
            sheet.append(list(columns))

        sanitized = 0
        rows_written = 0
        for row in rows:
            cells, hits = self._render_row(row, options)
            sanitized += hits
            sheet.append(cells)
            rows_written += 1
            if on_progress is not None and total:
                on_progress(min(100, rows_written * 100 // total))

        with AtomicWriter(path, options.overwrite) as handle:
            workbook.save(handle)
        if on_progress is not None:
            on_progress(100)
        return ExportResult(
            path=path,
            stats=ExportStats(
                rows_written=rows_written,
                columns_written=len(columns),
                bytes_written=Path(path).stat().st_size,
                sanitized_cells=sanitized,
            ),
        )

    def _render_row(self, row: list[object], options: ExportOptions) -> tuple[list[object], int]:
        cells: list[object] = []
        hits = 0
        for value in row:
            if isinstance(value, str):
                text, was = sanitize_formula(value, options.sanitize_formulas)
                hits += int(was)
                cells.append(text)
            else:
                cells.append(value)  # native number/bool/None -> typed Excel cell
        return cells, hits
