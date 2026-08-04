"""Normalization use case: schema/type-driven detection of normalizable cells + safe fills.

Qt-free. Given a dataset + template :class:`Schema` + :class:`HeaderMapping`, it decides *which*
cells are normalizable by the mapped column's declared type (an email normalizer only runs on EMAIL
columns, etc.) and emits ``normalize.<key>`` WARNING issues where the pure normalizer would change
the value. Those issues flow through the existing Fix-all pipeline (registered ``normalize.*``
fixers). It also proposes safe required-field fills (schema defaults only) and header renames. Never
mutates the dataset; deterministic.
"""

from __future__ import annotations

from collections.abc import Sequence

from importdoctor.domain.models.column import ColumnType
from importdoctor.domain.models.dataset import Dataset
from importdoctor.domain.models.issue import CellRef, Issue, Location, LocationScope, Severity
from importdoctor.domain.models.schema import HeaderMapping, Schema
from importdoctor.domain.normalize.normalizers import NORMALIZERS, normalize_header
from importdoctor.domain.rules.base import Fix

_FILL_RULE = "completeness.fill_default"

# Which normalizers to try for a column, by its declared type (first that changes a cell wins).
_KEYS_BY_TYPE: dict[ColumnType, tuple[str, ...]] = {
    ColumnType.EMAIL: ("email",),
    ColumnType.PHONE: ("phone",),
    ColumnType.DATE: ("date",),
    ColumnType.DATETIME: ("date",),
    ColumnType.INTEGER: ("currency", "number"),
    ColumnType.FLOAT: ("currency", "number"),
    ColumnType.DECIMAL: ("currency", "number"),
    ColumnType.STRING: ("whitespace_internal", "case"),
    ColumnType.UNKNOWN: ("whitespace_internal",),
}


class NormalizationService:
    """Detects normalizable cells (schema-driven), and proposes safe fills and header renames."""

    def detect(self, dataset: Dataset, schema: Schema, mapping: HeaderMapping) -> list[Issue]:
        """Emit ``normalize.<key>`` WARNING issues where a normalizer would change a cell."""
        issues: list[Issue] = []
        for column in schema.columns:
            incoming = mapping.incoming_for(column.name)
            if incoming is None:
                continue
            keys = _KEYS_BY_TYPE.get(column.type, ())
            if not keys:
                continue
            for row, value in enumerate(dataset.iter_column(incoming)):
                if not isinstance(value, str) or value == "":
                    continue
                for key in keys:
                    new = NORMALIZERS[key](value)
                    if new is not None and new != value:
                        issues.append(
                            Issue(
                                rule_id=f"normalize.{key}",
                                severity=Severity.WARNING,
                                message=f"{incoming!r} can be normalized ({key}).",
                                location=Location(LocationScope.CELL, row, incoming),
                            )
                        )
                        break  # one suggestion per cell (deterministic: first applicable key)
        return issues

    def fill_required_defaults(
        self, dataset: Dataset, schema: Schema, mapping: HeaderMapping
    ) -> list[Fix]:
        """Propose filling blank required cells — only where the schema declares a default."""
        fixes: list[Fix] = []
        for column in schema.columns:
            if not column.required or column.default is None:
                continue
            incoming = mapping.incoming_for(column.name)
            if incoming is None:
                continue
            for row, value in enumerate(dataset.iter_column(incoming)):
                if value is None or value == "":
                    fixes.append(
                        Fix(
                            rule_id=_FILL_RULE,
                            location=CellRef(row, incoming),
                            old_value=value,
                            new_value=column.default,
                            label=f"Fill default for {column.name}",
                            confidence=1.0,
                        )
                    )
        return fixes

    def normalize_headers(self, columns: Sequence[str]) -> HeaderMapping:
        """Propose canonical header names as a mapping (all columns; collisions keep original)."""
        assigned: set[str] = set()
        pairs: list[tuple[str, str]] = []
        for name in columns:
            canon = normalize_header(name) or name
            if canon in assigned:  # keep the original to preserve unique output headers
                canon = name
            assigned.add(canon)
            pairs.append((name, canon))
        return HeaderMapping(
            schema_id="normalize.headers",
            pairs=tuple(pairs),
            unmapped_incoming=(),
            unmapped_schema=(),
        )
