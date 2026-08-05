"""Completeness rules (catalog §1).

Emptiness is not one problem but several: a required field left blank, a placeholder standing
in for a value, whitespace that looks like data, a row with nothing in it, and a column that is
empty everywhere. Each calls for a different response from the user, so each is its own rule
rather than one rule with modes.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import cast

from importdoctor.domain.models.dataset import DatasetChunk
from importdoctor.domain.models.health import Dimension
from importdoctor.domain.models.issue import (
    FixSuggestion,
    Issue,
    Location,
    LocationScope,
    Severity,
)
from importdoctor.domain.rules.base import (
    BaseAccumulatingRule,
    BaseRule,
    CellUnit,
    ParamSpec,
    RowUnit,
    RuleContext,
    RuleMetadata,
    RuleScope,
    WorkUnit,
    register,
)
from importdoctor.infrastructure.rules import _params

_PLACEHOLDER_TOKENS = (
    "n/a",
    "na",
    "null",
    "none",
    "nil",
    "-",
    "--",
    "#n/a",
    "tbd",
    "unknown",
    "?",
)


def _is_blank(value: object) -> bool:
    """True for a cell a person would call empty, including whitespace-only text."""
    if value is None:
        return True
    return isinstance(value, str) and value.strip() == ""


@register.rule
class RequiredFieldRule(BaseRule):
    """Flags empty cells in columns configured as required.

    The required columns are supplied via the ``required_columns`` parameter (a collection
    of column names) on the :class:`RuleContext`.
    """

    metadata = RuleMetadata(
        rule_id="completeness.required_missing",
        title="Missing Required Value",
        category=RuleScope.CELL,
        dimension=Dimension.COMPLETENESS,
        default_severity=Severity.ERROR,
        description="Flags empty cells in columns marked required.",
        param_schema={"required_columns": ParamSpec(type=tuple, default=())},
        has_fixer=False,
    )

    def evaluate(self, unit: WorkUnit, ctx: RuleContext) -> Iterator[Issue]:
        if not isinstance(unit, CellUnit):
            return
        required = ctx.params.get("required_columns", ())
        if not isinstance(required, (tuple, list, set, frozenset)):
            return
        if unit.column in required and (unit.value is None or unit.value == ""):
            yield Issue(
                rule_id=self.rule_id,
                severity=self.metadata.default_severity,
                message=f"Required value is missing in column {unit.column!r}.",
                location=Location(LocationScope.CELL, unit.row, unit.column),
            )


@register.rule
class PlaceholderNullRule(BaseRule):
    """Flags sentinel values that stand in for a missing value."""

    metadata = RuleMetadata(
        rule_id="completeness.placeholder_null",
        title="Placeholder standing in for a missing value",
        category=RuleScope.CELL,
        dimension=Dimension.COMPLETENESS,
        default_severity=Severity.WARNING,
        description="Detects tokens like N/A, TBD, or -- that really mean the value is absent.",
        param_schema={
            "tokens": ParamSpec(type=tuple, default=_PLACEHOLDER_TOKENS, label="Tokens"),
            "columns": ParamSpec(type=tuple, default=(), label="Columns"),
        },
        has_fixer=True,
    )

    def targets_column(self, column: str, ctx: RuleContext) -> bool:
        configured = _params.columns(ctx)
        return not configured or column in configured

    def evaluate(self, unit: WorkUnit, ctx: RuleContext) -> Iterator[Issue]:
        if not isinstance(unit, CellUnit) or not _params.in_scope(unit, ctx):
            return
        if not isinstance(unit.value, str):
            return
        tokens = _params.columns(ctx, "tokens") or _PLACEHOLDER_TOKENS
        if unit.value.strip().casefold() not in {token.casefold() for token in tokens}:
            return
        yield Issue(
            rule_id=self.rule_id,
            severity=self.metadata.default_severity,
            message="This looks like a placeholder for a missing value rather than data.",
            location=Location(LocationScope.CELL, unit.row, unit.column),
            suggested_fix=FixSuggestion(
                fixer_id=self.rule_id, label="Clear the value", preview_value=""
            ),
        )


@register.rule
class NullVsEmptyRule(BaseRule):
    """Flags whitespace-only cells, which read as data but mean nothing."""

    metadata = RuleMetadata(
        rule_id="completeness.null_vs_empty",
        title="Whitespace where a value should be",
        category=RuleScope.CELL,
        dimension=Dimension.COMPLETENESS,
        default_severity=Severity.INFO,
        description="Detects cells holding only spaces, which are empty but do not look it.",
        param_schema={"columns": ParamSpec(type=tuple, default=(), label="Columns")},
        has_fixer=True,
    )

    def targets_column(self, column: str, ctx: RuleContext) -> bool:
        configured = _params.columns(ctx)
        return not configured or column in configured

    def evaluate(self, unit: WorkUnit, ctx: RuleContext) -> Iterator[Issue]:
        if not isinstance(unit, CellUnit) or not _params.in_scope(unit, ctx):
            return
        if not isinstance(unit.value, str) or unit.value == "" or unit.value.strip() != "":
            return
        yield Issue(
            rule_id=self.rule_id,
            severity=self.metadata.default_severity,
            message="This cell contains only spaces, so it is empty without looking empty.",
            location=Location(LocationScope.CELL, unit.row, unit.column),
            suggested_fix=FixSuggestion(
                fixer_id=self.rule_id, label="Clear the value", preview_value=""
            ),
        )


@register.rule
class WholeRowEmptyRule(BaseRule):
    """Flags rows where every cell is empty."""

    metadata = RuleMetadata(
        rule_id="completeness.whole_row_empty",
        title="Empty row",
        category=RuleScope.ROW,
        dimension=Dimension.COMPLETENESS,
        default_severity=Severity.WARNING,
        description="Detects rows carrying no data at all.",
        # No cell fixer: removing a row is a reversible DropRowsCommand (ADR-006) driven from
        # the bulk-remove flow, not a value replacement, and Fix addresses a single cell.
        has_fixer=False,
    )

    def evaluate(self, unit: WorkUnit, ctx: RuleContext) -> Iterator[Issue]:
        if not isinstance(unit, RowUnit) or not unit.values:
            return
        if not all(_is_blank(value) for value in unit.values.values()):
            return
        yield Issue(
            rule_id=self.rule_id,
            severity=self.metadata.default_severity,
            message="This row is completely empty.",
            location=Location(LocationScope.ROW, row=unit.row),
        )


@register.rule
class PartialRecordRule(BaseRule):
    """Flags rows with fewer populated fields than a record needs to be useful."""

    metadata = RuleMetadata(
        rule_id="completeness.partial_record",
        title="Mostly empty row",
        category=RuleScope.ROW,
        dimension=Dimension.COMPLETENESS,
        default_severity=Severity.WARNING,
        description="Detects rows populated too sparsely to be a usable record.",
        param_schema={
            "min_populated": ParamSpec(type=int, default=None, label="Minimum populated fields")
        },
        default_enabled=False,
    )

    def applies_to(self, ctx: RuleContext) -> bool:
        return ctx.params.get("min_populated") is not None

    def evaluate(self, unit: WorkUnit, ctx: RuleContext) -> Iterator[Issue]:
        if not isinstance(unit, RowUnit) or not unit.values:
            return
        minimum = _params.integer(ctx, "min_populated", 1)
        populated = sum(1 for value in unit.values.values() if not _is_blank(value))
        if populated == 0 or populated >= minimum:
            return  # a wholly empty row belongs to whole_row_empty
        yield Issue(
            rule_id=self.rule_id,
            severity=self.metadata.default_severity,
            message=f"Only {populated} of {len(unit.values)} fields are filled in.",
            location=Location(LocationScope.ROW, row=unit.row),
        )


@register.rule
class ConditionalRequiredRule(BaseRule):
    """Flags a field that is required only when another field has a particular value."""

    metadata = RuleMetadata(
        rule_id="completeness.conditional_required",
        title="Conditionally required value missing",
        category=RuleScope.ROW,
        dimension=Dimension.COMPLETENESS,
        default_severity=Severity.ERROR,
        description="Requires a field only when another field holds a given value.",
        param_schema={
            "when_column": ParamSpec(type=str, default="", label="When column"),
            "when_value": ParamSpec(type=str, default="", label="Has value"),
            "require": ParamSpec(type=str, default="", label="Then require"),
        },
        default_enabled=False,
    )

    def applies_to(self, ctx: RuleContext) -> bool:
        return bool(ctx.params.get("when_column")) and bool(ctx.params.get("require"))

    def evaluate(self, unit: WorkUnit, ctx: RuleContext) -> Iterator[Issue]:
        if not isinstance(unit, RowUnit):
            return
        when_column = _params.text(ctx, "when_column", "")
        when_value = _params.text(ctx, "when_value", "")
        required = _params.text(ctx, "require", "")
        if when_column not in unit.values or required not in unit.values:
            return
        trigger = unit.values[when_column]
        trigger_text = "" if trigger is None else str(trigger).strip()
        if when_value:
            if trigger_text.casefold() != when_value.casefold():
                return
        elif not trigger_text:
            return
        if not _is_blank(unit.values[required]):
            return
        yield Issue(
            rule_id=self.rule_id,
            severity=self.metadata.default_severity,
            message=(
                f"{required!r} is required when {when_column!r} is {trigger_text!r}, "
                "but it is empty."
            ),
            location=Location(LocationScope.CELL, unit.row, required),
        )


@register.rule
class WholeColumnEmptyRule(BaseAccumulatingRule):
    """Reports a column that is empty for every row.

    A full-pass judgement by definition: emptiness in one chunk says nothing about the rest.
    """

    metadata = RuleMetadata(
        rule_id="completeness.whole_column_empty",
        title="Empty column",
        category=RuleScope.COLUMN,
        dimension=Dimension.COMPLETENESS,
        default_severity=Severity.WARNING,
        description="Detects columns that hold no data anywhere in the file.",
    )

    def new_state(self) -> object:
        return {}

    def observe(self, chunk: DatasetChunk, state: object, ctx: RuleContext) -> None:
        populated = cast(dict[str, bool], state)
        for column, values in chunk.data.items():
            if column not in populated:
                populated[column] = False
            if not populated[column] and any(not _is_blank(value) for value in values):
                populated[column] = True

    def finalize(self, state: object, ctx: RuleContext) -> Iterator[Issue]:
        populated = cast(dict[str, bool], state)
        for column in sorted(populated):
            if populated[column]:
                continue
            yield Issue(
                rule_id=self.rule_id,
                severity=self.metadata.default_severity,
                message="This column is empty for every row.",
                location=Location(LocationScope.COLUMN, column=column),
            )
