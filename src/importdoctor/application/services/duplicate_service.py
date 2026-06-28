"""Duplicate-detection use case.

Wraps a :class:`DuplicateDetector` (injected; concrete adapter in infrastructure) to produce
duplicate groups, statistics, merge candidates, and per-row issues. Qt-free. See
``docs/03-engine/03-duplicate-detection.md``.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from importdoctor.application.tasks.cancellation import NullCancellationToken
from importdoctor.domain.models.dataset import Dataset
from importdoctor.domain.models.duplicates import (
    DuplicateGroup,
    NormalizationOptions,
    RepresentativeStrategy,
)
from importdoctor.domain.models.issue import Issue, Location, LocationScope, Severity
from importdoctor.domain.ports import CancellationToken, DuplicateDetector


@dataclass(frozen=True, slots=True)
class DuplicateStats:
    """Summary statistics for a duplicate-detection run."""

    total_rows: int
    group_count: int
    duplicate_rows: int  # rows beyond the survivor in each group


@dataclass(frozen=True, slots=True)
class MergeCandidate:
    """A proposed deduplication: keep ``survivor``, drop the rest of the group."""

    group_id: str
    survivor: int
    dropped_rows: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class DuplicateReport:
    """The product of a duplicate-detection run."""

    groups: tuple[DuplicateGroup, ...]
    stats: DuplicateStats


class DuplicateService:
    """Detects duplicates and derives statistics, merge candidates, and issues."""

    def __init__(self, detector: DuplicateDetector) -> None:
        self._detector = detector

    def detect(
        self,
        dataset: Dataset,
        key_columns: Sequence[str],
        cancel: CancellationToken | None = None,
        options: NormalizationOptions | None = None,
        representative: RepresentativeStrategy = RepresentativeStrategy.FIRST,
    ) -> DuplicateReport:
        """Detect duplicate groups and compute statistics."""
        groups = tuple(
            self._detector.detect(
                dataset,
                key_columns,
                cancel or NullCancellationToken(),
                options,
                representative,
            )
        )
        duplicate_rows = sum(len(g.members) - 1 for g in groups)
        stats = DuplicateStats(
            total_rows=dataset.n_rows(),
            group_count=len(groups),
            duplicate_rows=duplicate_rows,
        )
        return DuplicateReport(groups=groups, stats=stats)

    def merge_candidates(self, groups: Sequence[DuplicateGroup]) -> tuple[MergeCandidate, ...]:
        """Build keep-representative/drop-others merge candidates for ``groups``."""
        return tuple(
            MergeCandidate(
                group_id=group.group_id,
                survivor=group.representative,
                dropped_rows=tuple(r for r in group.member_rows if r != group.representative),
            )
            for group in groups
        )

    def to_issues(self, groups: Sequence[DuplicateGroup]) -> list[Issue]:
        """Emit one issue per non-representative duplicate row (row-scoped)."""
        issues: list[Issue] = []
        for group in groups:
            for member in group.members:
                if member.row_index == group.representative:
                    continue
                issues.append(
                    Issue(
                        rule_id=group.rule_id,
                        severity=Severity.WARNING,
                        message=(
                            f"Duplicate of row {group.representative} (group {group.group_id})."
                        ),
                        location=Location(LocationScope.ROW, row=member.row_index),
                    )
                )
        return issues
