"""Whitespace detection rule."""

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
from importdoctor.domain.rules.base import (
    BaseRule,
    CellUnit,
    RuleContext,
    RuleMetadata,
    RuleScope,
    WorkUnit,
    register,
)


@register.rule
class TrimWhitespaceRule(BaseRule):
    """Flags text cells with leading or trailing whitespace."""

    metadata = RuleMetadata(
        rule_id="whitespace.trim",
        title="Leading/Trailing Whitespace",
        category=RuleScope.CELL,
        dimension=Dimension.CONSISTENCY,
        default_severity=Severity.WARNING,
        description="Detects text cells with leading or trailing whitespace.",
        has_fixer=True,
    )

    def evaluate(self, unit: WorkUnit, ctx: RuleContext) -> Iterator[Issue]:
        if isinstance(unit, CellUnit) and isinstance(unit.value, str):
            if unit.value != unit.value.strip():
                yield Issue(
                    rule_id=self.rule_id,
                    severity=self.metadata.default_severity,
                    message="Value has leading or trailing whitespace.",
                    location=Location(LocationScope.CELL, unit.row, unit.column),
                    suggested_fix=FixSuggestion(
                        fixer_id=self.rule_id,
                        label="Trim whitespace",
                        preview_value=unit.value.strip(),
                    ),
                )
