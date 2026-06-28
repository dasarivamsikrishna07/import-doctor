"""Export configuration and result value objects (doc-10 model).

Canonical per ``docs/03-engine/10-export-engine.md`` (reconciliation #9). Pure data. The
``Exporter`` port (in ``domain/ports.py``) consumes these; concrete adapters live in
``infrastructure/exporters/``.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import Enum


class Quoting(Enum):
    """CSV quoting policy."""

    MINIMAL = "minimal"
    ALL = "all"
    NONNUMERIC = "nonnumeric"
    NONE = "none"


class FormulaSafety(Enum):
    """How risky cells (leading ``= + - @`` / tab / CR) are neutralized on export."""

    PREFIX_QUOTE = "prefix_quote"
    PREFIX_TAB = "prefix_tab"
    ESCAPE = "escape"
    NONE = "none"


class JsonShape(Enum):
    """JSON output shape."""

    RECORDS = "records"
    LINES = "lines"
    NESTED = "nested"


class ChangeLogFormat(Enum):
    """Change-log sidecar format."""

    CSV = "csv"
    JSON = "json"
    MARKDOWN = "markdown"


class XmlTargetKind(Enum):
    """Where a column's value goes in an XML record."""

    ELEMENT = "element"
    ATTRIBUTE = "attribute"
    TEXT = "text"


@dataclass(frozen=True, slots=True)
class XmlFieldMapping:
    """Maps a dataset column to an XML element/attribute/text node."""

    column: str
    target_kind: XmlTargetKind = XmlTargetKind.ELEMENT
    target_name: str | None = None  # defaults to the column name (sanitized)


@dataclass(frozen=True, slots=True)
class ColumnFormat:
    """A per-column Excel number-format code (XLSX)."""

    column: str
    excel_format: str


@dataclass(frozen=True, slots=True)
class ExportOptions:
    """Output settings honored by exporters / the export service.

    Cosmetic options (``autofit_columns``, ``number_formats``, XSD/xsi hints) are accepted for
    forward-compatibility; their full rendering is a documented future enhancement.
    """

    format_id: str
    encoding: str = "utf-8"
    write_bom: bool = False
    chunk_rows: int = 50_000
    include_columns: tuple[str, ...] | None = None
    column_order: tuple[str, ...] | None = None
    null_repr: str = ""
    date_format: str | None = None
    overwrite: bool = False
    emit_change_log: bool = False
    change_log_format: ChangeLogFormat = ChangeLogFormat.CSV

    # CSV / TSV
    delimiter: str = ","
    quoting: Quoting = Quoting.MINIMAL
    quote_char: str = '"'
    line_terminator: str = "\r\n"
    include_header: bool = True
    sanitize_formulas: FormulaSafety = FormulaSafety.PREFIX_QUOTE

    # XLSX
    sheet_name: str = "Sheet1"
    freeze_header: bool = True
    autofit_columns: bool = False
    number_formats: tuple[ColumnFormat, ...] = ()

    # JSON
    json_shape: JsonShape = JsonShape.RECORDS
    indent: int | None = 2
    nest_separator: str = "."
    json_ensure_ascii: bool = False

    # XML
    root_element: str = "rows"
    record_element: str = "row"
    column_mapping: tuple[XmlFieldMapping, ...] = ()
    xml_declaration: bool = True
    pretty_print: bool = True
    namespace: str | None = None

    extra: Mapping[str, object] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ExportStats:
    """Statistics about one export run."""

    rows_written: int
    columns_written: int
    bytes_written: int
    sanitized_cells: int = 0


@dataclass(frozen=True, slots=True)
class ExportResult:
    """The product of a successful export."""

    path: str
    stats: ExportStats
    change_log_path: str | None = None
