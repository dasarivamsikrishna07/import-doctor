"""Per-column constraint rules compiled from a :class:`Schema`.

Each rule is a pure CELL-scoped :class:`Rule` bound to one column and one constraint; the
schema compiler (application layer) instantiates them from a schema + header mapping. Their
``rule_id``s match the catalog ids in ``docs/03-engine/04-schema-validation.md`` §2 so paired
fixers apply. Uniqueness/structural checks are handled by the schema service, not here.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from datetime import date, datetime
from typing import ClassVar

from importdoctor.domain.models.column import ColumnType
from importdoctor.domain.models.health import Dimension
from importdoctor.domain.models.issue import Issue, Location, LocationScope, Severity
from importdoctor.domain.rules.base import (
    BaseRule,
    CellUnit,
    RuleContext,
    RuleMetadata,
    RuleScope,
    WorkUnit,
)


def _empty(value: object) -> bool:
    return value is None or value == ""


class _ColumnConstraintRule(BaseRule):
    """Base for a constraint bound to a single column."""

    def __init__(self, column: str) -> None:
        self._column = column

    @property
    def column(self) -> str:
        return self._column

    def evaluate(self, unit: WorkUnit, ctx: RuleContext) -> Iterator[Issue]:
        if not isinstance(unit, CellUnit) or unit.column != self._column:
            return
        message = self._check(unit.value)
        if message is not None:
            yield Issue(
                rule_id=self.rule_id,
                severity=self.metadata.default_severity,
                message=message,
                location=Location(LocationScope.CELL, unit.row, unit.column),
            )

    def _check(self, value: object) -> str | None:
        raise NotImplementedError  # pragma: no cover - abstract


class RequiredRule(_ColumnConstraintRule):
    metadata: ClassVar[RuleMetadata] = RuleMetadata(
        rule_id="completeness.required_missing",
        title="Required value missing",
        category=RuleScope.CELL,
        dimension=Dimension.COMPLETENESS,
        default_severity=Severity.ERROR,
        description="A required column has an empty value.",
    )

    def _check(self, value: object) -> str | None:
        if _empty(value):
            return f"Required value is missing in column {self._column!r}."
        return None


class RegexConstraintRule(_ColumnConstraintRule):
    metadata: ClassVar[RuleMetadata] = RuleMetadata(
        rule_id="validity.regex_constraint",
        title="Pattern mismatch",
        category=RuleScope.CELL,
        dimension=Dimension.VALIDITY,
        default_severity=Severity.ERROR,
        description="A value does not match the required pattern.",
    )

    def __init__(self, column: str, pattern: str) -> None:
        super().__init__(column)
        self._pattern = re.compile(pattern)

    def _check(self, value: object) -> str | None:
        if _empty(value):
            return None
        if not self._pattern.fullmatch(str(value)):
            return f"Value does not match the required pattern: {self._pattern.pattern}"
        return None


class RangeRule(_ColumnConstraintRule):
    metadata: ClassVar[RuleMetadata] = RuleMetadata(
        rule_id="validity.range_min_max",
        title="Out of range",
        category=RuleScope.CELL,
        dimension=Dimension.VALIDITY,
        default_severity=Severity.ERROR,
        description="A numeric value is outside the allowed range.",
    )

    def __init__(self, column: str, minimum: float | None, maximum: float | None) -> None:
        super().__init__(column)
        self._min = minimum
        self._max = maximum

    def _check(self, value: object) -> str | None:
        if _empty(value):
            return None
        try:
            number = float(value)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            return None  # type mismatch is reported by the type rule
        if self._min is not None and number < self._min:
            return f"Value {number} is below the minimum {self._min}."
        if self._max is not None and number > self._max:
            return f"Value {number} is above the maximum {self._max}."
        return None


class LengthRule(_ColumnConstraintRule):
    metadata: ClassVar[RuleMetadata] = RuleMetadata(
        rule_id="validity.length_constraint",
        title="Length out of bounds",
        category=RuleScope.CELL,
        dimension=Dimension.VALIDITY,
        default_severity=Severity.WARNING,
        description="A value's length is outside the allowed bounds.",
    )

    def __init__(self, column: str, min_len: int | None, max_len: int | None) -> None:
        super().__init__(column)
        self._min_len = min_len
        self._max_len = max_len

    def _check(self, value: object) -> str | None:
        if _empty(value):
            return None
        length = len(str(value))
        if self._min_len is not None and length < self._min_len:
            return f"Value is shorter than {self._min_len} characters."
        if self._max_len is not None and length > self._max_len:
            return f"Value is longer than {self._max_len} characters."
        return None


class EnumRule(_ColumnConstraintRule):
    metadata: ClassVar[RuleMetadata] = RuleMetadata(
        rule_id="validity.enum_allowed_values",
        title="Value not allowed",
        category=RuleScope.CELL,
        dimension=Dimension.VALIDITY,
        default_severity=Severity.ERROR,
        description="A value is not in the allowed set.",
    )

    def __init__(self, column: str, allowed: tuple[str, ...]) -> None:
        super().__init__(column)
        self._allowed = set(allowed)

    def _check(self, value: object) -> str | None:
        if _empty(value):
            return None
        if str(value) not in self._allowed:
            return f"Value {value!r} is not one of the allowed values."
        return None


class TypeRule(_ColumnConstraintRule):
    metadata: ClassVar[RuleMetadata] = RuleMetadata(
        rule_id="validity.type_mismatch",
        title="Type mismatch",
        category=RuleScope.CELL,
        dimension=Dimension.VALIDITY,
        default_severity=Severity.ERROR,
        description="A value does not match the declared column type.",
    )

    def __init__(self, column: str, expected: ColumnType) -> None:
        super().__init__(column)
        self._expected = expected

    def _check(self, value: object) -> str | None:
        if _empty(value):
            return None
        if _matches_type(str(value), self._expected):
            return None
        return f"Value {value!r} is not a valid {self._expected.value}."


_EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
_URL = re.compile(r"https?://\S+")


def _matches_type(text: str, expected: ColumnType) -> bool:
    if expected in (ColumnType.STRING, ColumnType.UNKNOWN, ColumnType.ENUM, ColumnType.PHONE):
        return True
    if expected == ColumnType.INTEGER:
        return _is_int(text)
    if expected in (ColumnType.DECIMAL, ColumnType.FLOAT):
        return _is_float(text)
    if expected == ColumnType.BOOLEAN:
        return text.strip().lower() in {"true", "false", "0", "1", "yes", "no"}
    if expected == ColumnType.DATE:
        return _is_iso(text, date.fromisoformat)
    if expected in (ColumnType.DATETIME, ColumnType.TIME):
        return _is_iso(text, datetime.fromisoformat)
    if expected == ColumnType.EMAIL:
        return bool(_EMAIL.fullmatch(text.strip()))
    if expected == ColumnType.URL:
        return bool(_URL.fullmatch(text.strip()))
    return True  # pragma: no cover - all enum members handled above


def _is_int(text: str) -> bool:
    try:
        int(text.strip())
    except ValueError:
        return False
    return True


def _is_float(text: str) -> bool:
    try:
        float(text.strip())
    except ValueError:
        return False
    return True


def _is_iso(text: str, parser: object) -> bool:
    try:
        parser(text.strip())  # type: ignore[operator]
    except ValueError:
        return False
    return True
