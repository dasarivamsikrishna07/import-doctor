"""Schema model (richer doc-04 shape) + JSON (de)serialization.

A ``Schema`` is a pure-domain contract: ordered :class:`ColumnSchema`s with types, requiredness,
and :class:`Constraints`, plus dataset-level options. Constraints map one-to-one onto catalog
rule ids (see ``docs/03-engine/04-schema-validation.md`` §2). Pure data: stdlib only.

Reconciliation #10: replaces the lean ``ColumnRule``/``Constraint``/``ConstraintKind`` shapes.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from importdoctor.domain.models.column import ColumnType
from importdoctor.domain.types import CellValue

SCHEMA_FORMAT_VERSION = 1


@dataclass(frozen=True, slots=True)
class Constraints:
    """Declarative column constraints; each maps to a catalog rule id."""

    regex: str | None = None
    min: float | str | None = None
    max: float | str | None = None
    min_len: int | None = None
    max_len: int | None = None
    enum: tuple[str, ...] | None = None
    unique: bool = False
    format: str | None = None
    nullable: bool = True


@dataclass(frozen=True, slots=True)
class ColumnSchema:
    """The contract for one column."""

    name: str
    type: ColumnType = ColumnType.STRING
    required: bool = False
    constraints: Constraints = field(default_factory=Constraints)
    description: str = ""
    aliases: tuple[str, ...] = ()
    default: CellValue = None


@dataclass(frozen=True, slots=True)
class Schema:
    """A named, versioned set of column contracts plus dataset-level options."""

    schema_id: str
    name: str
    version: int
    columns: tuple[ColumnSchema, ...]
    allow_extra_columns: bool = True
    primary_key: tuple[str, ...] = ()
    case_insensitive_headers: bool = True

    def __post_init__(self) -> None:
        names = [c.name for c in self.columns]
        if len(names) != len(set(names)):
            raise ValueError("Schema column names must be unique")
        for key in self.primary_key:
            if key not in names:
                raise ValueError(f"primary_key column {key!r} is not defined in the schema")

    def column(self, name: str) -> ColumnSchema | None:
        for column in self.columns:
            if column.name == name:
                return column
        return None

    def to_dict(self) -> dict[str, Any]:
        return {
            "format_version": SCHEMA_FORMAT_VERSION,
            "schema_id": self.schema_id,
            "name": self.name,
            "version": self.version,
            "allow_extra_columns": self.allow_extra_columns,
            "primary_key": list(self.primary_key),
            "case_insensitive_headers": self.case_insensitive_headers,
            "columns": [_column_to_dict(c) for c in self.columns],
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Schema:
        version = int(data.get("format_version", SCHEMA_FORMAT_VERSION))
        if version > SCHEMA_FORMAT_VERSION:
            raise ValueError(
                f"Schema format version {version} is newer than supported "
                f"({SCHEMA_FORMAT_VERSION}); please update Import Doctor."
            )
        return cls(
            schema_id=str(data["schema_id"]),
            name=str(data["name"]),
            version=int(data["version"]),
            columns=tuple(_column_from_dict(c) for c in data.get("columns", [])),
            allow_extra_columns=bool(data.get("allow_extra_columns", True)),
            primary_key=tuple(data.get("primary_key", ())),
            case_insensitive_headers=bool(data.get("case_insensitive_headers", True)),
        )


@dataclass(frozen=True, slots=True)
class HeaderMapping:
    """Binds incoming headers to schema columns before validation."""

    schema_id: str
    pairs: tuple[tuple[str, str], ...]
    unmapped_incoming: tuple[str, ...] = ()
    unmapped_schema: tuple[str, ...] = ()

    def incoming_for(self, schema_column: str) -> str | None:
        """The incoming header mapped to ``schema_column``, if any."""
        for incoming, target in self.pairs:
            if target == schema_column:
                return incoming
        return None


@dataclass(frozen=True, slots=True)
class InferenceOptions:
    """Options governing draft-schema inference from a sample."""

    sample_rows: int = 1000
    type_confidence: float = 0.95
    infer_enum_max_cardinality: int = 25
    infer_required_threshold: float = 1.0
    infer_regex: bool = False


def _constraints_to_dict(constraints: Constraints) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if constraints.regex is not None:
        out["regex"] = constraints.regex
    if constraints.min is not None:
        out["min"] = constraints.min
    if constraints.max is not None:
        out["max"] = constraints.max
    if constraints.min_len is not None:
        out["min_len"] = constraints.min_len
    if constraints.max_len is not None:
        out["max_len"] = constraints.max_len
    if constraints.enum is not None:
        out["enum"] = list(constraints.enum)
    if constraints.unique:
        out["unique"] = True
    if constraints.format is not None:
        out["format"] = constraints.format
    if not constraints.nullable:
        out["nullable"] = False
    return out


def _constraints_from_dict(data: Mapping[str, Any]) -> Constraints:
    enum = data.get("enum")
    return Constraints(
        regex=data.get("regex"),
        min=data.get("min"),
        max=data.get("max"),
        min_len=data.get("min_len"),
        max_len=data.get("max_len"),
        enum=tuple(enum) if enum is not None else None,
        unique=bool(data.get("unique", False)),
        format=data.get("format"),
        nullable=bool(data.get("nullable", True)),
    )


def _column_to_dict(column: ColumnSchema) -> dict[str, Any]:
    out: dict[str, Any] = {
        "name": column.name,
        "type": column.type.name,
        "required": column.required,
    }
    constraints = _constraints_to_dict(column.constraints)
    if constraints:
        out["constraints"] = constraints
    if column.description:
        out["description"] = column.description
    if column.aliases:
        out["aliases"] = list(column.aliases)
    if column.default is not None:
        out["default"] = column.default
    return out


def _column_from_dict(data: Mapping[str, Any]) -> ColumnSchema:
    return ColumnSchema(
        name=str(data["name"]),
        type=ColumnType[str(data.get("type", "STRING")).upper()],
        required=bool(data.get("required", False)),
        constraints=_constraints_from_dict(data.get("constraints", {})),
        description=str(data.get("description", "")),
        aliases=tuple(data.get("aliases", ())),
        default=data.get("default"),
    )
