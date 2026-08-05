"""Non-printable / control-character detection rule."""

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
class NonPrintableRule(BaseRule):
    """Flags text cells containing non-printable / control characters."""

    metadata = RuleMetadata(
        rule_id="encoding.non_printable",
        title="Non-Printable Characters",
        category=RuleScope.CELL,
        dimension=Dimension.VALIDITY,
        default_severity=Severity.WARNING,
        description="Detects cells containing non-printable or control characters.",
        has_fixer=True,
    )

    def evaluate(self, unit: WorkUnit, ctx: RuleContext) -> Iterator[Issue]:
        if isinstance(unit, CellUnit) and isinstance(unit.value, str):
            cleaned = "".join(ch for ch in unit.value if ch.isprintable())
            if cleaned != unit.value:
                yield Issue(
                    rule_id=self.rule_id,
                    severity=self.metadata.default_severity,
                    message="Value contains non-printable characters.",
                    location=Location(LocationScope.CELL, unit.row, unit.column),
                    suggested_fix=FixSuggestion(
                        fixer_id=self.rule_id,
                        label="Remove non-printable characters",
                        preview_value=cleaned,
                    ),
                )
