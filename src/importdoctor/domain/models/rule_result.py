"""Per-rule outcome summary — the bridge between validation and the health score.

Richer doc-05 shape (reconciliation #1): carries ``dimension``, ``evaluated_rows``, and
``rule_weight`` so :class:`~importdoctor.application.services.health_service.HealthService`
can aggregate without re-deriving them. See ``docs/03-engine/05-health-score.md`` §2.
"""

from __future__ import annotations

from dataclasses import dataclass

from importdoctor.domain.models.health import Dimension, Outcome


@dataclass(frozen=True, slots=True)
class RuleResult:
    """Summary of one rule's execution over a dataset.

    Attributes:
        rule_id: The rule that produced this result.
        dimension: The data-quality dimension the rule measures.
        passed: Count of cells/rows that satisfied the rule.
        warnings: Count of WARNING-severity hits.
        failures: Count of ERROR-severity hits.
        affected_rows: Distinct rows with at least one issue from this rule.
        evaluated_rows: Rows evaluated.
        rule_weight: Relative importance within the dimension (default 1.0).
        infos: Count of INFO-severity hits. Reported, but never an ``Outcome``: informational
            findings explain a dimension without penalising it.
    """

    rule_id: str
    dimension: Dimension
    passed: int
    warnings: int
    failures: int
    affected_rows: int
    evaluated_rows: int
    rule_weight: float = 1.0
    infos: int = 0

    def __post_init__(self) -> None:
        for name in ("passed", "warnings", "failures", "infos", "affected_rows", "evaluated_rows"):
            if getattr(self, name) < 0:
                raise ValueError(f"RuleResult.{name} must be non-negative")
        if self.affected_rows > self.evaluated_rows:
            raise ValueError("RuleResult.affected_rows cannot exceed evaluated_rows")
        if self.rule_weight < 0:
            raise ValueError("RuleResult.rule_weight must be non-negative")

    @property
    def issue_count(self) -> int:
        """Total issues this rule produced, at every severity.

        INFO used to be left out, so a rule that flagged rows reported "0 issues" beside a
        non-zero affected-row count in the same table. The spec (05-health-score.md §7) has this
        number explaining *why* a dimension is low, which it cannot do while silently dropping a
        severity.
        """
        return self.warnings + self.failures + self.infos

    @property
    def outcome(self) -> Outcome:
        """Collapsed outcome: any failure ⇒ FAILED; else any warning ⇒ WARNING; else PASSED."""
        if self.failures > 0:
            return Outcome.FAILED
        if self.warnings > 0:
            return Outcome.WARNING
        return Outcome.PASSED

    @property
    def outcome_score(self) -> float:
        """Outcome score (Passed=1.0 / Warning=0.5 / Failed=0.0)."""
        return self.outcome.score

    @property
    def affected_ratio(self) -> float:
        """Fraction of evaluated rows affected, in ``[0, 1]`` (0 when nothing evaluated)."""
        if self.evaluated_rows == 0:
            return 0.0
        return self.affected_rows / self.evaluated_rows
