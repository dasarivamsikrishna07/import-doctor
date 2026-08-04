"""Schema validation use case.

Compiles a :class:`Schema` (+ header mapping) into per-column constraint rules, runs them
through the existing :class:`RuleEngine` (so schema issues stream and score identically to
ad-hoc validation), and adds structural (missing/extra column) and cross-row uniqueness checks.
Also auto-maps headers and infers a draft schema. Qt-free.

Reconciliation #10/#11: the doc's ``SchemaValidator`` port is realized as an application
service (the engine lives in this layer); cross-row uniqueness is checked in-service rather
than via a finalize-phase rule (deferred). Constraint rules live in ``domain/rules/constraints``.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence

from importdoctor.application.engine.rule_engine import RuleEngine, ValidationReport
from importdoctor.application.tasks.cancellation import NullCancellationToken
from importdoctor.domain.models.column import ColumnType
from importdoctor.domain.models.dataset import Dataset
from importdoctor.domain.models.issue import Issue, Location, LocationScope, Severity
from importdoctor.domain.models.schema import (
    ColumnSchema,
    Constraints,
    HeaderMapping,
    InferenceOptions,
    Schema,
)
from importdoctor.domain.ports import CancellationToken
from importdoctor.domain.rules.base import Rule
from importdoctor.domain.rules.constraints import (
    EnumRule,
    LengthRule,
    RangeRule,
    RegexConstraintRule,
    RequiredRule,
    TypeRule,
)

_HEADER_MISMATCH = "structure.header_mismatch"
_COLUMN_UNIQUE = "uniqueness.column_unique"
_TYPE_INFERENCE_ORDER = (
    ColumnType.BOOLEAN,
    ColumnType.INTEGER,
    ColumnType.DECIMAL,
    ColumnType.DATE,
    ColumnType.DATETIME,
    ColumnType.EMAIL,
    ColumnType.URL,
)


class SchemaService:
    """Validates datasets against a schema, maps headers, and infers draft schemas."""

    def __init__(self, engine: RuleEngine | None = None) -> None:
        self._engine = engine or RuleEngine()

    # --- header mapping ---
    def map_headers(self, columns: Sequence[str], schema: Schema) -> HeaderMapping:
        """Bind incoming ``columns`` to schema columns (exact → alias → normalized)."""
        fold = schema.case_insensitive_headers
        remaining = list(columns)
        pairs: list[tuple[str, str]] = []
        for column in schema.columns:
            match = _find_header(column, remaining, fold)
            if match is not None:
                pairs.append((match, column.name))
                remaining.remove(match)
        mapped_targets = {target for _, target in pairs}
        unmapped_schema = tuple(c.name for c in schema.columns if c.name not in mapped_targets)
        return HeaderMapping(
            schema_id=schema.schema_id,
            pairs=tuple(pairs),
            unmapped_incoming=tuple(remaining),
            unmapped_schema=unmapped_schema,
        )

    # --- validation ---
    def validate_report(
        self,
        dataset: Dataset,
        schema: Schema,
        mapping: HeaderMapping | None = None,
        cancel: CancellationToken | None = None,
    ) -> ValidationReport:
        """Validate ``dataset`` against ``schema`` and return a full report."""
        mapping = mapping or self.map_headers([c.name for c in dataset.columns], schema)
        token = cancel or NullCancellationToken()
        structural = self._structural_issues(schema, mapping)
        rules = tuple(self._compile(schema, mapping))
        report = self._engine.run(dataset, rules, token)
        uniqueness = self._uniqueness_issues(dataset, schema, mapping)
        return ValidationReport(
            issues=(*structural, *report.issues, *uniqueness),
            rule_results=report.rule_results,
        )

    def validate(
        self, dataset: Dataset, schema: Schema, mapping: HeaderMapping | None = None
    ) -> Iterator[Issue]:
        """Yield schema-validation issues (port-compatible)."""
        yield from self.validate_report(dataset, schema, mapping).issues

    def _structural_issues(self, schema: Schema, mapping: HeaderMapping) -> list[Issue]:
        issues: list[Issue] = []
        for column in schema.columns:
            if column.required and mapping.incoming_for(column.name) is None:
                issues.append(
                    Issue(
                        rule_id=_HEADER_MISMATCH,
                        severity=Severity.ERROR,
                        message=f"Required column {column.name!r} is missing from the file.",
                        location=Location(LocationScope.DATASET),
                    )
                )
        if not schema.allow_extra_columns:
            for extra in mapping.unmapped_incoming:
                issues.append(
                    Issue(
                        rule_id=_HEADER_MISMATCH,
                        severity=Severity.ERROR,
                        message=f"Unexpected column {extra!r} is not allowed by the schema.",
                        location=Location(LocationScope.COLUMN, column=extra),
                    )
                )
        return issues

    def _compile(self, schema: Schema, mapping: HeaderMapping) -> Iterator[Rule]:
        for column in schema.columns:
            incoming = mapping.incoming_for(column.name)
            if incoming is None:
                continue
            yield from _column_rules(incoming, column)

    def _uniqueness_issues(
        self, dataset: Dataset, schema: Schema, mapping: HeaderMapping
    ) -> list[Issue]:
        unique_columns = {c.name for c in schema.columns if c.constraints.unique}
        unique_columns.update(schema.primary_key)
        issues: list[Issue] = []
        for name in sorted(unique_columns):
            incoming = mapping.incoming_for(name)
            if incoming is None:
                continue
            seen: dict[object, int] = {}
            for row, value in enumerate(dataset.iter_column(incoming)):
                if value is None or value == "":
                    continue
                if value in seen:
                    issues.append(
                        Issue(
                            rule_id=_COLUMN_UNIQUE,
                            severity=Severity.ERROR,
                            message=f"Duplicate value in unique column {incoming!r} "
                            f"(first seen at row {seen[value]}).",
                            location=Location(LocationScope.CELL, row, incoming),
                        )
                    )
                else:
                    seen[value] = row
        return issues

    # --- inference ---
    def infer(self, sample: Dataset, options: InferenceOptions | None = None) -> Schema:
        """Infer a deterministic draft schema from a sample dataset."""
        options = options or InferenceOptions()
        limit = min(sample.n_rows(), options.sample_rows)
        columns = []
        for spec in sample.columns:
            values = [sample.get(row, spec.name) for row in range(limit)]
            non_empty = [v for v in values if v is not None and v != ""]
            columns.append(self._infer_column(spec.name, values, non_empty, options))
        return Schema(schema_id="draft", name="Draft schema", version=1, columns=tuple(columns))

    def _infer_column(
        self,
        name: str,
        values: Sequence[object],
        non_empty: Sequence[object],
        options: InferenceOptions,
    ) -> ColumnSchema:
        required = bool(values) and len(non_empty) / len(values) >= options.infer_required_threshold
        column_type = _infer_type(non_empty, options.type_confidence)
        constraints = Constraints()
        distinct = {str(v) for v in non_empty}
        if (
            non_empty
            and len(distinct) <= options.infer_enum_max_cardinality
            and column_type
            in (
                ColumnType.STRING,
                ColumnType.ENUM,
            )
        ):
            constraints = Constraints(enum=tuple(sorted(distinct)))
            column_type = ColumnType.ENUM
        return ColumnSchema(name=name, type=column_type, required=required, constraints=constraints)


def _column_rules(incoming: str, column: ColumnSchema) -> Iterator[Rule]:
    if column.required:
        yield RequiredRule(incoming)
    if column.type not in (ColumnType.STRING, ColumnType.UNKNOWN, ColumnType.ENUM):
        yield TypeRule(incoming, column.type)
    constraints = column.constraints
    if constraints.regex is not None:
        yield RegexConstraintRule(incoming, constraints.regex)
    if _is_number(constraints.min) or _is_number(constraints.max):
        yield RangeRule(incoming, _as_number(constraints.min), _as_number(constraints.max))
    if constraints.min_len is not None or constraints.max_len is not None:
        yield LengthRule(incoming, constraints.min_len, constraints.max_len)
    if constraints.enum is not None:
        yield EnumRule(incoming, constraints.enum)


def _normalize(name: str) -> str:
    return re.sub(r"[^0-9a-z]", "", name.casefold())


def _find_header(column: ColumnSchema, candidates: list[str], fold: bool) -> str | None:
    for candidate in candidates:  # exact (optionally case-insensitive)
        if candidate == column.name or (fold and candidate.casefold() == column.name.casefold()):
            return candidate
    alias_set = {a.casefold() for a in column.aliases} if fold else set(column.aliases)
    for candidate in candidates:  # alias
        key = candidate.casefold() if fold else candidate
        if key in alias_set:
            return candidate
    # Normalized match against the column name AND its aliases (punctuation/spacing-insensitive),
    # so headers like "E-Mail Address" match the alias "email address".
    targets = {_normalize(column.name)} | {_normalize(a) for a in column.aliases}
    for candidate in candidates:  # normalized
        if _normalize(candidate) in targets:
            return candidate
    return None


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _as_number(value: float | str | None) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _infer_type(non_empty: Sequence[object], confidence: float) -> ColumnType:
    if not non_empty:
        return ColumnType.STRING
    from importdoctor.domain.rules.constraints import _matches_type  # local: shared type checks

    total = len(non_empty)
    for candidate in _TYPE_INFERENCE_ORDER:
        matches = sum(1 for v in non_empty if _matches_type(str(v), candidate))
        if matches / total >= confidence:
            return candidate
    return ColumnType.STRING
