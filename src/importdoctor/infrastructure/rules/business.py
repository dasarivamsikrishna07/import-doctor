"""Cross-column and business rules (catalog §4.3, §5).

These are the checks that need more than one field to make sense: a date that must not precede
another date, a total that must equal its parts, a code that must exist in a reference list.
They are the rules a business analyst would write down, so all of them are configured rather
than guessed — an unconfigured business rule stays silent instead of inventing a policy.
"""

from __future__ import annotations

from collections.abc import Iterator

from importdoctor.domain.models.health import Dimension
from importdoctor.domain.models.issue import (
    FixSuggestion,
    Issue,
    Location,
    LocationScope,
    Severity,
)
from importdoctor.domain.rules import predicates as p
from importdoctor.domain.rules.base import (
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
from importdoctor.domain.types import CellValue
from importdoctor.infrastructure.rules import _params

_COMPARISONS = ("<=", "<", ">=", ">", "==", "!=")


@register.rule
class CrossFieldLogicRule(BaseRule):
    """Flags rows where two fields contradict each other.

    Compares two columns with one operator — ``start_date <= end_date``, ``discount <= total``.
    Dates compare as dates and numbers as numbers, so the same rule serves both without the
    user having to say which they meant.
    """

    metadata = RuleMetadata(
        rule_id="accuracy.cross_field_logic",
        title="Fields contradict each other",
        category=RuleScope.ROW,
        dimension=Dimension.ACCURACY,
        default_severity=Severity.WARNING,
        description="Checks a relationship between two columns, such as a start before an end.",
        param_schema={
            "left": ParamSpec(type=str, default="", label="First column"),
            "operator": ParamSpec(type=str, default="<=", choices=_COMPARISONS, label="Must be"),
            "right": ParamSpec(type=str, default="", label="Second column"),
        },
        default_enabled=False,
    )

    def applies_to(self, ctx: RuleContext) -> bool:
        return bool(ctx.params.get("left")) and bool(ctx.params.get("right"))

    def evaluate(self, unit: WorkUnit, ctx: RuleContext) -> Iterator[Issue]:
        if not isinstance(unit, RowUnit):
            return
        left_name = _params.text(ctx, "left", "")
        right_name = _params.text(ctx, "right", "")
        operator = _params.text(ctx, "operator", "<=")
        if left_name not in unit.values or right_name not in unit.values:
            return
        pair = _comparable(unit.values[left_name], unit.values[right_name])
        if pair is None:
            return
        left, right = pair
        if _holds(left, right, operator):
            return
        yield Issue(
            rule_id=self.rule_id,
            severity=self.metadata.default_severity,
            message=(
                f"{left_name!r} should be {operator} {right_name!r}, but this row has "
                f"{unit.values[left_name]!r} and {unit.values[right_name]!r}."
            ),
            location=Location(LocationScope.CELL, unit.row, left_name),
        )


def _comparable(left: CellValue, right: CellValue) -> tuple[float, float] | None:
    """Both values as comparable numbers, or ``None`` if they cannot be compared.

    Dates become ordinals so the same numeric comparison serves dates and amounts alike.
    """
    left_text, right_text = p.as_text(left), p.as_text(right)
    if left_text is None or right_text is None:
        return None
    left_date, right_date = p.parse_date(left_text), p.parse_date(right_text)
    if left_date is not None and right_date is not None:
        return float(left_date.toordinal()), float(right_date.toordinal())
    left_number, right_number = p.parse_number(left_text), p.parse_number(right_text)
    if left_number is None or right_number is None:
        return None
    return left_number, right_number


def _holds(left: float, right: float, operator: str) -> bool:
    if operator == "<":
        return left < right
    if operator == "<=":
        return left <= right
    if operator == ">":
        return left > right
    if operator == ">=":
        return left >= right
    if operator == "==":
        return left == right
    if operator == "!=":
        return left != right
    return True  # an unknown operator is a configuration error, not a data defect


@register.rule
class ReferentialRule(BaseRule):
    """Flags values absent from a reference list (a foreign key that does not resolve)."""

    metadata = RuleMetadata(
        rule_id="consistency.referential",
        title="Value not in the reference list",
        category=RuleScope.CELL,
        dimension=Dimension.CONSISTENCY,
        default_severity=Severity.ERROR,
        description="Checks codes against a list of values the target system will accept.",
        param_schema={
            "ref_values": ParamSpec(type=tuple, default=(), label="Accepted values"),
            "columns": ParamSpec(type=tuple, default=(), label="Columns"),
            "case_insensitive": ParamSpec(type=bool, default=True, label="Ignore case"),
        },
        default_enabled=False,
    )

    def applies_to(self, ctx: RuleContext) -> bool:
        return bool(_params.columns(ctx, "ref_values")) and bool(_params.columns(ctx))

    def targets_column(self, column: str, ctx: RuleContext) -> bool:
        configured = _params.columns(ctx)
        return not configured or column in configured

    def evaluate(self, unit: WorkUnit, ctx: RuleContext) -> Iterator[Issue]:
        if not isinstance(unit, CellUnit) or not _params.in_scope(unit, ctx):
            return
        text = p.as_text(unit.value)
        if text is None:
            return
        accepted = _params.columns(ctx, "ref_values")
        fold = _params.flag(ctx, "case_insensitive", True)
        haystack = {v.casefold() for v in accepted} if fold else set(accepted)
        if (text.casefold() if fold else text) in haystack:
            return
        yield Issue(
            rule_id=self.rule_id,
            severity=self.metadata.default_severity,
            message=(
                "This value is not in the reference list, so the target system will reject it."
            ),
            location=Location(LocationScope.CELL, unit.row, unit.column),
        )


@register.rule
class TruncationRule(BaseRule):
    """Flags values that look cut off at a field limit."""

    metadata = RuleMetadata(
        rule_id="accuracy.truncation",
        title="Value looks truncated",
        category=RuleScope.CELL,
        dimension=Dimension.ACCURACY,
        default_severity=Severity.WARNING,
        description="Detects values sitting exactly at a length cap, or ending mid-word.",
        param_schema={
            "cap": ParamSpec(type=int, default=None, label="Field length cap"),
            "columns": ParamSpec(type=tuple, default=(), label="Columns"),
        },
        default_enabled=False,
    )

    def applies_to(self, ctx: RuleContext) -> bool:
        return ctx.params.get("cap") is not None

    def targets_column(self, column: str, ctx: RuleContext) -> bool:
        configured = _params.columns(ctx)
        return not configured or column in configured

    def evaluate(self, unit: WorkUnit, ctx: RuleContext) -> Iterator[Issue]:
        if not isinstance(unit, CellUnit) or not _params.in_scope(unit, ctx):
            return
        text = p.as_text(unit.value)
        if text is None:
            return
        cap = _params.integer(ctx, "cap", 0)
        ends_in_ellipsis = text.endswith(("...", "…"))
        if len(text) != cap and not ends_in_ellipsis:
            return
        yield Issue(
            rule_id=self.rule_id,
            severity=self.metadata.default_severity,
            message=(
                "This value stops exactly at the field limit, so some of it was probably lost."
                if not ends_in_ellipsis
                else "This value ends in an ellipsis, so it was probably shortened."
            ),
            location=Location(LocationScope.CELL, unit.row, unit.column),
        )


@register.rule
class ValueCanonicalizeRule(BaseRule):
    """Flags known variants of a value and proposes the canonical spelling."""

    metadata = RuleMetadata(
        rule_id="consistency.value_canonicalize",
        title="Value written in a non-standard form",
        category=RuleScope.CELL,
        dimension=Dimension.CONSISTENCY,
        default_severity=Severity.INFO,
        description="Maps known variants such as USA and U.S.A. onto one agreed spelling.",
        param_schema={
            "mapping": ParamSpec(type=dict, default={}, label="Variant to canonical"),
            "columns": ParamSpec(type=tuple, default=(), label="Columns"),
        },
        has_fixer=True,
        default_enabled=False,
    )

    def applies_to(self, ctx: RuleContext) -> bool:
        return isinstance(ctx.params.get("mapping"), dict) and bool(ctx.params["mapping"])

    def targets_column(self, column: str, ctx: RuleContext) -> bool:
        configured = _params.columns(ctx)
        return not configured or column in configured

    def evaluate(self, unit: WorkUnit, ctx: RuleContext) -> Iterator[Issue]:
        if not isinstance(unit, CellUnit) or not _params.in_scope(unit, ctx):
            return
        text = p.as_text(unit.value)
        raw_mapping = ctx.params.get("mapping")
        if text is None or not isinstance(raw_mapping, dict):
            return
        folded = {str(k).casefold(): str(v) for k, v in raw_mapping.items()}
        canonical = folded.get(text.casefold())
        if canonical is None or canonical == text:
            return
        yield Issue(
            rule_id=self.rule_id,
            severity=self.metadata.default_severity,
            message=f"This is a variant spelling; the agreed form is {canonical!r}.",
            location=Location(LocationScope.CELL, unit.row, unit.column),
            suggested_fix=FixSuggestion(
                fixer_id=self.rule_id, label=f"Use {canonical!r}", preview_value=canonical
            ),
        )


@register.rule
class TypeMismatchRule(BaseRule):
    """Flags values that cannot be read as the type a column is declared to hold."""

    metadata = RuleMetadata(
        rule_id="validity.type_mismatch",
        title="Value does not match the declared type",
        category=RuleScope.CELL,
        dimension=Dimension.VALIDITY,
        default_severity=Severity.ERROR,
        description="Checks values against the type a target system expects for the column.",
        param_schema={
            "type": ParamSpec(
                type=str,
                default="number",
                choices=("number", "integer", "date", "boolean"),
                label="Expected type",
            ),
            "columns": ParamSpec(type=tuple, default=(), label="Columns"),
        },
        default_enabled=False,
    )

    def applies_to(self, ctx: RuleContext) -> bool:
        return bool(_params.columns(ctx))

    def targets_column(self, column: str, ctx: RuleContext) -> bool:
        configured = _params.columns(ctx)
        return not configured or column in configured

    def evaluate(self, unit: WorkUnit, ctx: RuleContext) -> Iterator[Issue]:
        if not isinstance(unit, CellUnit) or not _params.in_scope(unit, ctx):
            return
        text = p.as_text(unit.value)
        if text is None:
            return
        expected = _params.text(ctx, "type", "number")
        if _matches_type(text, expected):
            return
        yield Issue(
            rule_id=self.rule_id,
            severity=self.metadata.default_severity,
            message=f"This value cannot be read as a {expected}.",
            location=Location(LocationScope.CELL, unit.row, unit.column),
        )


def _matches_type(text: str, expected: str) -> bool:
    if expected == "date":
        return p.parse_date(text) is not None
    if expected == "boolean":
        return text.casefold() in {"y", "n", "yes", "no", "true", "false", "t", "f", "1", "0"}
    number = p.parse_number(text)
    if number is None:
        return False
    return number == int(number) if expected == "integer" else True
