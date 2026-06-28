"""CSV / TSV exporter (stdlib ``csv``, streaming, formula-injection-safe)."""

from __future__ import annotations

import csv
import io
from pathlib import Path

from importdoctor.domain.errors import OperationCancelled
from importdoctor.domain.models.dataset import Dataset
from importdoctor.domain.models.export import ExportOptions, ExportResult, ExportStats, Quoting
from importdoctor.domain.ports import CancellationToken, ProgressFn
from importdoctor.infrastructure.exporters._common import (
    AtomicWriter,
    iter_rows,
    resolve_columns,
    sanitize_formula,
)

_QUOTING: dict[Quoting, int] = {
    Quoting.MINIMAL: csv.QUOTE_MINIMAL,
    Quoting.ALL: csv.QUOTE_ALL,
    Quoting.NONNUMERIC: csv.QUOTE_NONNUMERIC,
    Quoting.NONE: csv.QUOTE_NONE,
}


class CsvExporter:
    """Exports a dataset to delimited text (CSV/TSV)."""

    @property
    def format_id(self) -> str:
        return "csv"

    @property
    def extensions(self) -> frozenset[str]:
        return frozenset({"csv", "tsv"})

    @property
    def default_extension(self) -> str:
        return "csv"

    def supports(self, options: ExportOptions) -> bool:
        return options.format_id in {"csv", "tsv"}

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
        sanitized = 0
        rows_written = 0
        with AtomicWriter(path, options.overwrite) as handle:
            if options.write_bom and options.encoding.lower() in {"utf-8", "utf8"}:
                handle.write(b"\xef\xbb\xbf")
            buffer = io.StringIO(newline="")
            writer = csv.writer(
                buffer,
                delimiter=options.delimiter,
                quotechar=options.quote_char,
                quoting=_QUOTING[options.quoting],  # type: ignore[arg-type]
                lineterminator=options.line_terminator,
                escapechar="\\" if options.quoting is Quoting.NONE else None,
            )
            if options.include_header:
                writer.writerow(list(columns))
            for row in iter_rows(dataset, columns, options.chunk_rows):
                if token.is_cancelled():
                    raise OperationCancelled("Export was cancelled.")
                rendered, hits = self._render_row(row, options)
                sanitized += hits
                writer.writerow(rendered)
                rows_written += 1
                handle.write(buffer.getvalue().encode(options.encoding))
                buffer.seek(0)
                buffer.truncate(0)
                if on_progress is not None and total:
                    on_progress(min(100, rows_written * 100 // total))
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

    def _render_row(self, row: list[object], options: ExportOptions) -> tuple[list[str], int]:
        out: list[str] = []
        hits = 0
        for value in row:
            if value is None:
                out.append(options.null_repr)
                continue
            text, was = sanitize_formula(str(value), options.sanitize_formulas)
            hits += int(was)
            out.append(text)
        return out, hits
