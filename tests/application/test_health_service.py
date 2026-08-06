"""Tests for the health-score aggregation service."""

from __future__ import annotations

from importdoctor.application.services.health_service import HealthService
from importdoctor.domain.models.health import Band, Dimension, DimensionWeights
from importdoctor.domain.models.rule_result import RuleResult


def _rr(
    rule_id: str,
    dimension: Dimension,
    *,
    fail: int = 0,
    warn: int = 0,
    affected: int = 0,
    evaluated: int = 1000,
    weight: float = 1.0,
) -> RuleResult:
    return RuleResult(
        rule_id=rule_id,
        dimension=dimension,
        passed=evaluated - affected,
        warnings=warn,
        failures=fail,
        affected_rows=affected,
        evaluated_rows=evaluated,
        rule_weight=weight,
    )


def test_empty_results_is_na() -> None:
    score = HealthService().compute([], evaluated_rows=0, computed_at=1.0)
    assert score.overall is None
    assert score.band is None
    assert score.grade() == "N/A"
    # All six dimensions still appear in the breakdown, each N/A.
    assert {d.dimension for d in score.dimensions} == set(Dimension)
    assert all(d.value is None for d in score.dimensions)


def test_zero_weight_rules_make_dimension_na() -> None:
    # A dimension whose only rule has weight 0 has an undefined value -> N/A, excluded.
    score = HealthService().compute(
        [_rr("a", Dimension.VALIDITY, fail=10, affected=10, weight=0.0)],
        evaluated_rows=100,
        computed_at=1.0,
    )
    by_dim = {d.dimension: d.value for d in score.dimensions}
    assert by_dim[Dimension.VALIDITY] is None
    assert score.overall is None  # no present dimensions


def test_all_passing_is_100_good() -> None:
    score = HealthService().compute(
        [_rr("a", Dimension.VALIDITY)], evaluated_rows=1000, computed_at=2.0
    )
    assert score.overall == 100.0
    assert score.band is Band.GOOD


def test_worked_example_matches_doc_section_4() -> None:
    # Reproduces docs/03-engine/05-health-score.md §4 (overall 96.19, displayed 96).
    results = [
        _rr("required.email", Dimension.COMPLETENESS, fail=50, affected=50),
        _rr("required.name", Dimension.COMPLETENESS),
        _rr("date.format", Dimension.VALIDITY, fail=120, affected=120),
        _rr("number.range", Dimension.VALIDITY, warn=30, affected=30),
        _rr("unique.email", Dimension.UNIQUENESS, fail=80, affected=80, weight=2.0),
        _rr("enum.country", Dimension.ACCURACY, fail=10, affected=10),
        _rr("consistency.state_zip", Dimension.CONSISTENCY),
    ]
    score = HealthService().compute(results, evaluated_rows=1000, computed_at=3.0)
    assert score.overall is not None
    assert round(score.overall, 2) == 96.19
    # The arithmetic is in the Good range, but this example carries ERROR failures, so the band
    # is capped: "Good" means export-ready and an unresolved error blocks the import (§3).
    assert score.band is Band.FAIR

    by_dim = {d.dimension: d.value for d in score.dimensions}
    assert by_dim[Dimension.COMPLETENESS] == 97.5
    assert by_dim[Dimension.VALIDITY] == 93.25
    assert by_dim[Dimension.UNIQUENESS] == 92.0
    assert by_dim[Dimension.ACCURACY] == 99.0
    assert by_dim[Dimension.CONSISTENCY] == 100.0
    assert by_dim[Dimension.TIMELINESS] is None  # no rule -> N/A, excluded from overall


def test_fixing_a_rule_raises_the_score() -> None:
    svc = HealthService()
    before = svc.compute(
        [_rr("date.format", Dimension.VALIDITY, fail=120, affected=120)],
        evaluated_rows=1000,
        computed_at=1.0,
    )
    after = svc.compute(
        [_rr("date.format", Dimension.VALIDITY)],  # all repaired
        evaluated_rows=1000,
        computed_at=2.0,
    )
    assert before.overall is not None and after.overall is not None
    assert after.overall > before.overall
    assert after.overall == 100.0


def test_config_hash_is_stable_and_weight_sensitive() -> None:
    svc = HealthService()
    results = [_rr("a", Dimension.VALIDITY, fail=10, affected=10)]
    s1 = svc.compute(results, evaluated_rows=100, computed_at=1.0)
    s2 = svc.compute(results, evaluated_rows=100, computed_at=9.0)
    assert s1.config_hash == s2.config_hash  # same weights -> same hash
    s3 = svc.compute(
        results,
        evaluated_rows=100,
        computed_at=1.0,
        weights=DimensionWeights(validity=3.0),
    )
    assert s3.config_hash != s1.config_hash


def test_total_issues_counted() -> None:
    score = HealthService().compute(
        [_rr("a", Dimension.VALIDITY, fail=5, warn=2, affected=7)],
        evaluated_rows=100,
        computed_at=1.0,
    )
    assert score.total_issues == 7
    assert score.total_rows == 100


def test_snapshot_round_trips_dimensions() -> None:
    svc = HealthService()
    score = svc.compute([_rr("a", Dimension.VALIDITY)], evaluated_rows=10, computed_at=5.0)
    snap = svc.snapshot(score, cause="initial")
    assert snap.cause == "initial"
    assert snap.at == 5.0
    assert snap.overall == score.overall
    assert set(snap.dimensions) == set(Dimension)


def test_from_report() -> None:
    from importdoctor.application.engine.rule_engine import ValidationReport
    from importdoctor.domain.models.issue import Issue, Location, LocationScope, Severity

    issue = Issue("a", Severity.ERROR, "m", Location(LocationScope.CELL, 0, "x"))
    report = ValidationReport(
        issues=(issue,),
        rule_results=(_rr("a", Dimension.VALIDITY, fail=1, affected=1, evaluated=10),),
    )
    score = HealthService().from_report(report, evaluated_rows=10, computed_at=1.0)
    assert score.total_issues == 1
    assert score.total_rows == 10


class _FakeConfig:
    def __init__(self, values: dict[str, float]) -> None:
        self._values = values

    def get_float(self, key: str, default: float = 0.0) -> float:
        return self._values.get(key, default)


def test_default_weights_from_config() -> None:
    config = _FakeConfig({"health.weights.validity": 5.0})
    weights = HealthService(config).default_weights()  # type: ignore[arg-type]
    assert weights.validity == 5.0
    assert weights.completeness == 1.5  # default for unset keys


def test_an_unresolved_error_is_never_reported_as_export_ready() -> None:
    """A five-row invoice file holding 2026-02-30 scored 98 and was labelled Export-ready.

    The score averages over rules, so a few severe hits among many passing ones still land in
    the nineties. The number is honest about how much data is clean; the band must not claim
    the file can be shipped.
    """
    results = [
        _rr("validity.date_invalid", Dimension.VALIDITY, fail=1, affected=1),
        _rr("consistency.state_zip", Dimension.CONSISTENCY),
    ]
    score = HealthService().compute(results, evaluated_rows=500, computed_at=1.0)
    assert score.overall is not None and score.overall >= 90.0  # the arithmetic still says 90+
    assert score.band is Band.FAIR  # but not export-ready


def test_warnings_alone_do_not_cap_the_band() -> None:
    """Only errors block an import; a warning-only file can still be export-ready."""
    results = [
        _rr("whitespace.trim", Dimension.CONSISTENCY, warn=5, affected=5),
        _rr("required.name", Dimension.COMPLETENESS),
    ]
    score = HealthService().compute(results, evaluated_rows=500, computed_at=1.0)
    assert score.band is Band.GOOD
