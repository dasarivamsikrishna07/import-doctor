"""Column identity and type taxonomy.

A column's stable identity is its ``name`` (not its positional ``index``), so cell
references and fixes survive column reordering. See
``docs/02-architecture/02-domain-model.md`` §6.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class ColumnType(Enum):
    """The logical type of a column's values (inferred, or declared in a schema)."""

    STRING = "string"
    INTEGER = "integer"
    FLOAT = "float"
    DECIMAL = "decimal"
    BOOLEAN = "boolean"
    DATE = "date"
    DATETIME = "datetime"
    TIME = "time"
    EMAIL = "email"
    PHONE = "phone"
    URL = "url"
    ENUM = "enum"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class ColumnSpec:
    """Describes one column of a dataset.

    Attributes:
        name: Stable identity used by ``CellRef``/``Location`` (must be unique within a
            dataset).
        index: Current positional order; may change if columns are reordered.
        inferred_type: Best-effort logical type, ``UNKNOWN`` until inference runs.
    """

    name: str
    index: int
    inferred_type: ColumnType = ColumnType.UNKNOWN
