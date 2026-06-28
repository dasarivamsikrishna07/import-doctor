"""Health-score domain types (richer doc-05 model).

Canonical per ``docs/03-engine/05-health-score.md`` (reconciliation #1 — see
``docs/RECONCILIATIONS.md``). The aggregation that produces a :class:`HealthScore` lives in
``application/services/health_service.py``; these are pure data types.

N/A handling: doc §5 types ``overall`` as ``float`` but §11 requires an empty dataset / no
rules run to read **N/A** (not 0). Implemented as ``overall: float | None`` and
``band: Band | None`` (``None`` ⇒ N/A), consistent with ``DimensionScore.value``.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum


class Dimension(Enum):
    """A data-quality dimension the health score rolls up by."""

    COMPLETENESS = "completeness"
    VALIDITY = "validity"
    UNIQUENESS = "uniqueness"
    CONSISTENCY = "consistency"
    ACCURACY = "accuracy"
    TIMELINESS = "timeliness"


class Outcome(Enum):
    """A rule's overall outcome over the dataset."""

    PASSED = "passed"
    WARNING = "warning"
    FAILED = "failed"

    @property
    def score(self) -> float:
        """Outcome score: Passed=1.0, Warning=0.5, Failed=0.0."""
        return _OUTCOME_SCORE[self]


_OUTCOME_SCORE: dict[Outcome, float] = {
    Outcome.PASSED: 1.0,
    Outcome.WARNING: 0.5,
    Outcome.FAILED: 0.0,
}


class Band(Enum):
    """A health band for the gauge color (docs/03-engine/05-health-score.md §3)."""

    GOOD = "Good"
    FAIR = "Fair"
    POOR = "Poor"
    CRITICAL = "Critical"

    @classmethod
    def for_score(cls, overall: float) -> Band:
        """Map a 0-100 score to its band."""
        if overall >= 90.0:
            return cls.GOOD
        if overall >= 70.0:
            return cls.FAIR
        if overall >= 40.0:
            return cls.POOR
        return cls.CRITICAL


@dataclass(frozen=True, slots=True)
class RuleScore:
    """Per-rule contribution to the health score.

    ``score`` is ``1 - (1 - outcome.score) * affected_ratio`` in ``[0, 1]``.
    """

    rule_id: str
    dimension: Dimension
    outcome: Outcome
    affected_rows: int
    evaluated_rows: int
    rule_weight: float
    score: float
    issue_count: int

    def __post_init__(self) -> None:
        if self.affected_rows < 0 or self.evaluated_rows < 0 or self.issue_count < 0:
            raise ValueError("RuleScore counts must be non-negative")
        if self.affected_rows > self.evaluated_rows:
            raise ValueError("RuleScore.affected_rows cannot exceed evaluated_rows")
        if self.rule_weight < 0:
            raise ValueError("RuleScore.rule_weight must be non-negative")
        if not 0.0 <= self.score <= 1.0:
            raise ValueError(f"RuleScore.score must be in [0, 1], got {self.score}")


@dataclass(frozen=True, slots=True)
class DimensionScore:
    """A dimension's rolled-up score (``value`` is 0-100, or ``None`` if no rules ran)."""

    dimension: Dimension
    value: float | None
    weight: float
    rules: tuple[RuleScore, ...]

    def __post_init__(self) -> None:
        if self.value is not None and not 0.0 <= self.value <= 100.0:
            raise ValueError(f"DimensionScore.value must be in [0, 100], got {self.value}")
        if self.weight < 0:
            raise ValueError("DimensionScore.weight must be non-negative")


@dataclass(frozen=True, slots=True)
class HealthScore:
    """A 0-100 overall score plus per-dimension breakdown and provenance.

    ``overall``/``band`` are ``None`` when no dimensions are present (empty dataset or no
    rules executed) — displayed as N/A.
    """

    overall: float | None
    band: Band | None
    dimensions: tuple[DimensionScore, ...]
    total_rows: int
    total_issues: int
    computed_at: float
    config_hash: str

    def __post_init__(self) -> None:
        if self.overall is not None and not 0.0 <= self.overall <= 100.0:
            raise ValueError(f"HealthScore.overall must be in [0, 100], got {self.overall}")
        if (self.overall is None) != (self.band is None):
            raise ValueError("HealthScore.overall and band must both be set or both be None")

    def grade(self) -> str:
        """The band label, or ``'N/A'`` when the score is undefined."""
        return self.band.value if self.band is not None else "N/A"


@dataclass(frozen=True, slots=True)
class DimensionWeights:
    """Configurable per-dimension weights for the overall aggregate (defaults from §3)."""

    completeness: float = 1.5
    validity: float = 1.5
    uniqueness: float = 1.0
    consistency: float = 1.0
    accuracy: float = 1.0
    timeliness: float = 0.5

    def __post_init__(self) -> None:
        if any(v < 0 for v in self._values()):
            raise ValueError("DimensionWeights must be non-negative")
        if not any(self._values()):
            raise ValueError("DimensionWeights cannot all be zero")

    def _values(self) -> tuple[float, ...]:
        return (
            self.completeness,
            self.validity,
            self.uniqueness,
            self.consistency,
            self.accuracy,
            self.timeliness,
        )

    def weight_for(self, dimension: Dimension) -> float:
        return {
            Dimension.COMPLETENESS: self.completeness,
            Dimension.VALIDITY: self.validity,
            Dimension.UNIQUENESS: self.uniqueness,
            Dimension.CONSISTENCY: self.consistency,
            Dimension.ACCURACY: self.accuracy,
            Dimension.TIMELINESS: self.timeliness,
        }[dimension]


@dataclass(frozen=True, slots=True)
class HealthSnapshot:
    """A point-in-time health record for the trend chart."""

    overall: float | None
    band: Band | None
    dimensions: Mapping[Dimension, float | None]
    at: float
    cause: str
