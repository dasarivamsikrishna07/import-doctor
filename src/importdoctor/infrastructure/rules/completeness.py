"""Required-field (completeness) detection rule."""

from __future__ import annotations

from collections.abc import Iterator

from importdoctor.domain.models.health import Dimension
from importdoctor.domain.models.issue import Issue, Location, LocationScope, Severity
from importdoctor.domain.rules.base import (
    BaseRule,
    CellUnit,
    ParamSpec,
    RuleContext,
    RuleMetadata,
    RuleScope,
    WorkUnit,
    register,
)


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
