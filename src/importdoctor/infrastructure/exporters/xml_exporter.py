"""XML exporter (lxml incremental ``xmlfile``, streaming, namespace/attribute mapping)."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from pathlib import Path

from lxml import etree

from importdoctor.domain.errors import OperationCancelled
from importdoctor.domain.models.dataset import Dataset
from importdoctor.domain.models.export import (
    ExportOptions,
    ExportResult,
    ExportStats,
    XmlFieldMapping,
    XmlTargetKind,
)
from importdoctor.domain.ports import CancellationToken, ProgressFn
from importdoctor.infrastructure.exporters._common import AtomicWriter, iter_rows, resolve_columns

_INVALID_NAME = re.compile(r"[^A-Za-z0-9_.-]")


class XmlExporter:
    """Exports a dataset to XML (one record element per row)."""

    @property
    def format_id(self) -> str:
        return "xml"

    @property
    def extensions(self) -> frozenset[str]:
        return frozenset({"xml"})

    @property
    def default_extension(self) -> str:
        return "xml"

    def supports(self, options: ExportOptions) -> bool:
        return options.format_id == "xml"

    def export(
        self,
        dataset: Dataset,
        path: str,
        options: ExportOptions,
        token: CancellationToken,
        on_progress: ProgressFn | None = None,
    ) -> ExportResult:
        columns = resolve_columns(dataset, options)
        mapping = {m.column: m for m in options.column_mapping}
        total = dataset.n_rows()
        rows_written = 0
        nsmap = {None: options.namespace} if options.namespace else None
        with AtomicWriter(path, options.overwrite) as handle:
            with etree.xmlfile(handle, encoding=options.encoding) as xf:
                if options.xml_declaration:
                    xf.write_declaration()
                with xf.element(options.root_element, nsmap=nsmap):
                    for row in iter_rows(dataset, columns, options.chunk_rows):
                        if token.is_cancelled():
                            raise OperationCancelled("Export was cancelled.")
                        element = self._record_element(columns, row, options, mapping)
                        xf.write(element, pretty_print=options.pretty_print)
                        rows_written += 1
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
            ),
        )

    def _record_element(
        self,
        columns: Sequence[str],
        row: Sequence[object],
        options: ExportOptions,
        mapping: Mapping[str, XmlFieldMapping],
    ) -> etree._Element:
        record = etree.Element(options.record_element)
        for column, value in zip(columns, row, strict=True):
            text = "" if value is None else str(value)
            spec = mapping.get(column)
            kind = spec.target_kind if spec else XmlTargetKind.ELEMENT
            name = _sanitize_name(spec.target_name if spec and spec.target_name else column)
            if kind is XmlTargetKind.ATTRIBUTE:
                record.set(name, text)
            elif kind is XmlTargetKind.TEXT:
                record.text = text
            else:
                child = etree.SubElement(record, name)
                child.text = text
        return record


def _sanitize_name(name: str) -> str:
    cleaned = _INVALID_NAME.sub("_", name)
    if not cleaned or not (cleaned[0].isalpha() or cleaned[0] == "_"):
        cleaned = f"_{cleaned}"
    return cleaned
