"""JSON / JSONL exporter (streaming RECORDS / LINES / NESTED)."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path

from importdoctor.domain.errors import OperationCancelled
from importdoctor.domain.models.dataset import Dataset
from importdoctor.domain.models.export import ExportOptions, ExportResult, ExportStats, JsonShape
from importdoctor.domain.ports import CancellationToken, ProgressFn
from importdoctor.infrastructure.exporters._common import AtomicWriter, iter_rows, resolve_columns


class JsonExporter:
    """Exports a dataset to JSON (array / lines / nested)."""

    @property
    def format_id(self) -> str:
        return "json"

    @property
    def extensions(self) -> frozenset[str]:
        return frozenset({"json", "jsonl", "ndjson"})

    @property
    def default_extension(self) -> str:
        return "json"

    def supports(self, options: ExportOptions) -> bool:
        return options.format_id == "json"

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
        lines = options.json_shape is JsonShape.LINES
        rows_written = 0
        with AtomicWriter(path, options.overwrite) as handle:
            if not lines:
                handle.write(b"[")
            first = True
            for row in iter_rows(dataset, columns, options.chunk_rows):
                if token.is_cancelled():
                    raise OperationCancelled("Export was cancelled.")
                record = self._record(columns, row, options)
                if lines:
                    text = json.dumps(record, ensure_ascii=options.json_ensure_ascii)
                    handle.write((text + "\n").encode(options.encoding))
                else:
                    text = json.dumps(
                        record, ensure_ascii=options.json_ensure_ascii, indent=options.indent
                    )
                    handle.write((b"" if first else b",") + text.encode(options.encoding))
                first = False
                rows_written += 1
                if on_progress is not None and total:
                    on_progress(min(100, rows_written * 100 // total))
            if not lines:
                handle.write(b"]")
        if on_progress is not None:
            on_progress(100)
        return ExportResult(
            path=path,
            stats=ExportStats(
                rows_written=rows_written,
                columns_written=len(columns),
                bytes_written=Path(path).stat().st_size,
            ),
        )

    def _record(
        self, columns: Sequence[str], row: Sequence[object], options: ExportOptions
    ) -> Mapping[str, object]:
        flat = dict(zip(columns, row, strict=True))
        if options.json_shape is JsonShape.NESTED:
            return _nest(flat, options.nest_separator)
        return flat


def _nest(flat: Mapping[str, object], separator: str) -> dict[str, object]:
    out: dict[str, object] = {}
    for key, value in flat.items():
        parts = key.split(separator)
        node = out
        for part in parts[:-1]:
            child = node.setdefault(part, {})
            if not isinstance(child, dict):
                child = {}
                node[part] = child
            node = child
        node[parts[-1]] = value
    return out
