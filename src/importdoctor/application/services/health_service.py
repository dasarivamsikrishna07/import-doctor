"""Health-score aggregation (application layer).

Deterministic computation of a :class:`HealthScore` from per-rule :class:`RuleResult`s, per
the formulas in ``docs/03-engine/05-health-score.md`` §2-§3. Pure (no Qt/pandas/I/O);
``computed_at`` is injected so results are reproducible (ADR-001).
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence

from importdoctor.application.engine.rule_engine import ValidationReport
from importdoctor.domain.models.health import (
    Band,
    Dimension,
    DimensionScore,
    DimensionWeights,
    HealthScore,
    HealthSnapshot,
    RuleScore,
)
from importdoctor.domain.models.rule_result import RuleResult
from importdoctor.domain.ports import ConfigStore


class HealthService:
    """Aggregates rule results into a health score and trend snapshots."""

    def __init__(self, config: ConfigStore | None = None) -> None:
        self._config = config

    def default_weights(self) -> DimensionWeights:
        """Dimension weights from config (key prefix ``health.weights.*``) or the defaults."""
        if self._config is None:
            return DimensionWeights()
        d = DimensionWeights()
        return DimensionWeights(
            completeness=self._config.get_float("health.weights.completeness", d.completeness),
            validity=self._config.get_float("health.weights.validity", d.validity),
            uniqueness=self._config.get_float("health.weights.uniqueness", d.uniqueness),
            consistency=self._config.get_float("health.weights.consistency", d.consistency),
            accuracy=self._config.get_float("health.weights.accuracy", d.accuracy),
            timeliness=self._config.get_float("health.weights.timeliness", d.timeliness),
        )

    def compute(
        self,
        rule_results: Sequence[RuleResult],
        evaluated_rows: int,
        computed_at: float,
        weights: DimensionWeights | None = None,
        total_issues: int | None = None,
    ) -> HealthScore:
        """Aggregate ``rule_results`` into a :class:`HealthScore` (pure, deterministic)."""
        weights = weights or self.default_weights()
        scores_by_dimension: dict[Dimension, list[RuleScore]] = {}
        for result in rule_results:
            scores_by_dimension.setdefault(result.dimension, []).append(self._rule_score(result))

        dimension_scores: list[DimensionScore] = []
        for dimension in Dimension:  # stable order for determinism
            rules = tuple(scores_by_dimension.get(dimension, ()))
            value = _dimension_value(rules)
            dimension_scores.append(
                DimensionScore(
                    dimension=dimension,
                    value=value,
                    weight=weights.weight_for(dimension),
                    rules=rules,
                )
            )

        overall, band = _overall(
            dimension_scores,
            has_errors=any(result.failures > 0 for result in rule_results),
        )
        issues = (
            total_issues
            if total_issues is not None
            else sum(result.issue_count for result in rule_results)
        )
        return HealthScore(
            overall=overall,
            band=band,
            dimensions=tuple(dimension_scores),
            total_rows=evaluated_rows,
            total_issues=issues,
            computed_at=computed_at,
            config_hash=_config_hash(weights),
        )

    def from_report(
        self,
        report: ValidationReport,
        evaluated_rows: int,
        computed_at: float,
        weights: DimensionWeights | None = None,
    ) -> HealthScore:
        """Compute a health score directly from a :class:`ValidationReport`."""
        return self.compute(
            report.rule_results,
            evaluated_rows,
            computed_at,
            weights,
            total_issues=len(report.issues),
        )

    def snapshot(self, score: HealthScore, cause: str) -> HealthSnapshot:
        """Build a trend snapshot from a computed score."""
        return HealthSnapshot(
            overall=score.overall,
            band=score.band,
            dimensions={d.dimension: d.value for d in score.dimensions},
            at=score.computed_at,
            cause=cause,
        )

    @staticmethod
    def _rule_score(result: RuleResult) -> RuleScore:
        score = 1.0 - (1.0 - result.outcome.score) * result.affected_ratio
        return RuleScore(
            rule_id=result.rule_id,
            dimension=result.dimension,
            outcome=result.outcome,
            affected_rows=result.affected_rows,
            evaluated_rows=result.evaluated_rows,
            rule_weight=result.rule_weight,
            score=score,
            issue_count=result.issue_count,
        )


def _dimension_value(rules: tuple[RuleScore, ...]) -> float | None:
    if not rules:
        return None
    denominator = sum(r.rule_weight for r in rules)
    if denominator == 0:
        return None
    numerator = sum(r.rule_weight * r.score for r in rules)
    return 100.0 * numerator / denominator


def _overall(
    dimension_scores: Sequence[DimensionScore], *, has_errors: bool
) -> tuple[float | None, Band | None]:
    present = [d for d in dimension_scores if d.value is not None]
    denominator = sum(d.weight for d in present)
    if not present or denominator == 0:
        return None, None
    numerator = sum(d.weight * d.value for d in present if d.value is not None)
    overall = numerator / denominator
    band = Band.for_score(overall)
    if has_errors and band is Band.GOOD:
        # "Good" means export-ready (05-health-score.md §3). Averaging over fifty rules leaves a
        # few severe hits in the nineties, so a five-row invoice file holding the impossible date
        # 2026-02-30 scored 98 and was called export-ready. The number stands; the claim does not.
        band = Band.FAIR
    return overall, band


def _config_hash(weights: DimensionWeights) -> str:
    """A stable short hash of the weights, for trend comparability."""
    return hashlib.blake2b(repr(weights).encode("utf-8"), digest_size=8).hexdigest()
