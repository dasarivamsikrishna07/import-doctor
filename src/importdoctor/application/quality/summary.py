"""Roll up already-computed results into a single dashboard :class:`QualitySummary`.

This is a *pure derivation*: it categorizes the existing :class:`Issue` list (by ``rule_id`` /
severity) and reads the already-computed :class:`HealthScore`, template :class:`ReadinessSummary`,
and duplicate count. It performs no validation and no dataset scan — there is exactly one source of
truth for each number (no duplicate calculations).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from importdoctor.domain.models.health import HealthScore
from importdoctor.domain.models.issue import Issue, Severity
from importdoctor.domain.models.template import ReadinessSummary

# rule_id buckets for the dashboard (kept in one place so categorization is not duplicated).
_MISSING_REQUIRED = {
    "structure.header_mismatch",
    "completeness.required_missing",
    "completeness.required-field",
}
_DUPLICATE_RULES = {"uniqueness.duplicate_key", "uniqueness.column_unique"}


@dataclass(frozen=True, slots=True)
class QualitySummary:
    """A dashboard-ready snapshot of dataset quality (all fields derived, never recomputed)."""

    overall: float | None
    band: str
    ready: bool | None  # None when no template has been prepared
    total_rows: int
    total_issues: int
    errors: int
    warnings: int
    infos: int
    duplicates: int
    missing_required: int
    invalid_formats: int
    normalization_opportunities: int


def summarize(
    issues: Sequence[Issue],
    health: HealthScore | None,
    *,
    readiness: ReadinessSummary | None = None,
    duplicate_rows: int = 0,
) -> QualitySummary:
    """Categorize ``issues`` + combine with ``health``/``readiness`` into a summary (no rescan)."""
    errors = warnings = infos = 0
    missing = invalid = normalization = dup_from_issues = 0
    for issue in issues:
        if issue.severity is Severity.ERROR:
            errors += 1
        elif issue.severity is Severity.WARNING:
            warnings += 1
        else:
            infos += 1
        rule_id = issue.rule_id
        if rule_id in _MISSING_REQUIRED:
            missing += 1
        if rule_id.startswith("validity."):
            invalid += 1
        if rule_id.startswith("normalize."):
            normalization += 1
        if rule_id in _DUPLICATE_RULES:
            dup_from_issues += 1

    return QualitySummary(
        overall=health.overall if health is not None else None,
        band=health.grade() if health is not None else "N/A",
        ready=readiness.ready if readiness is not None else None,
        total_rows=health.total_rows if health is not None else 0,
        total_issues=len(issues),
        errors=errors,
        warnings=warnings,
        infos=infos,
        duplicates=duplicate_rows or dup_from_issues,
        missing_required=missing,
        invalid_formats=invalid,
        normalization_opportunities=normalization,
    )
