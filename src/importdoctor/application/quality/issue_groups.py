"""Group repetitive findings so a validation result stays actionable.

A real 200,000-row municipal export produces ~89,000 issues, two thirds of which are one
cosmetic rule reporting the same thing about the same columns. Listing those individually is
not a report, it is a wall — the 545 genuinely interesting findings are invisible inside it.

Grouping is a *presentation* decision, so it happens here rather than in the engine: the
:class:`ValidationReport` keeps every issue, which is what "Fix all" needs to build one fix per
cell and what drill-down needs to show the offending rows. A group carries its own issues, so
expanding one costs nothing extra.

Two guarantees the grouping must not break:

* **Nothing important is collapsed.** Errors are what the user must act on individually, so a
  group only replaces its issues in the summary view when it is below the error severity or
  large enough that listing it helps nobody.
* **The order never varies.** Groups sort by severity, then size, then rule and column — a
  total order over values that do not depend on dict iteration, locale, or timing.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from importdoctor.domain.models.issue import Issue, Severity

#: Groups at or below this size are not worth summarising — the summary would be longer than
#: simply showing the rows.
SMALL_GROUP = 5

#: How many issues a group offers as immediate examples before the user asks for the rest.
PREVIEW_EXAMPLES = 3

_SEVERITY_ORDER = {Severity.ERROR: 0, Severity.WARNING: 1, Severity.INFO: 2}


@dataclass(frozen=True, slots=True)
class IssueGroup:
    """One rule's findings within one column, with the issues kept for drill-down."""

    rule_id: str
    severity: Severity
    column: str | None
    issues: tuple[Issue, ...]

    @property
    def count(self) -> int:
        return len(self.issues)

    @property
    def is_collapsible(self) -> bool:
        """Whether the summary should stand in for the individual rows.

        Errors are always listed: a user has to look at each one to decide what to do, and a
        count tells them nothing they can act on. Small groups are listed because collapsing
        three rows into "3 rows affected" costs a click and saves no space.
        """
        return self.severity is not Severity.ERROR and self.count > SMALL_GROUP

    @property
    def examples(self) -> tuple[Issue, ...]:
        """The first few issues, in row order, to show alongside the summary."""
        return self.issues[:PREVIEW_EXAMPLES]

    @property
    def affected_rows(self) -> int:
        """Distinct rows involved — the number a user judges the scale of a problem by."""
        return len({issue.location.row for issue in self.issues if issue.location.row is not None})

    def summary(self) -> str:
        """A one-line description of the whole group, in plain language."""
        rows = self.affected_rows
        where = f" in {self.column!r}" if self.column else ""
        if rows and rows != self.count:
            scale = f"{self.count} values across {rows} rows"
        elif rows:
            scale = f"{rows} rows" if rows > 1 else "1 row"
        else:
            scale = f"{self.count} findings"
        return f"{self.issues[0].message} ({scale}{where})"


def group_issues(issues: Iterable[Issue]) -> tuple[IssueGroup, ...]:
    """Bucket ``issues`` by rule and column, ordered deterministically.

    Ordering is by severity (errors first), then by size descending so the biggest problems
    lead, then by rule id and column so equal-sized groups never swap places between runs.
    """
    buckets: dict[tuple[str, str | None], list[Issue]] = {}
    for issue in issues:
        buckets.setdefault((issue.rule_id, issue.location.column), []).append(issue)

    groups = [
        IssueGroup(
            rule_id=rule_id,
            severity=_dominant_severity(found),
            column=column,
            issues=tuple(found),
        )
        for (rule_id, column), found in buckets.items()
    ]
    groups.sort(key=lambda g: (_SEVERITY_ORDER[g.severity], -g.count, g.rule_id, g.column or ""))
    return tuple(groups)


def _dominant_severity(issues: Sequence[Issue]) -> Severity:
    """The most serious severity present, so a group is never softer than its worst member."""
    return min((issue.severity for issue in issues), key=lambda s: _SEVERITY_ORDER[s])


@dataclass(frozen=True, slots=True)
class GroupedIssues:
    """The grouped view of a validation run, plus the totals a header needs."""

    groups: tuple[IssueGroup, ...]

    @property
    def total_issues(self) -> int:
        return sum(group.count for group in self.groups)

    @property
    def displayed_rows(self) -> int:
        """How many rows the summary view shows: one per collapsed group, else one per issue.

        This is the number that says whether the result is readable at all.
        """
        return sum(1 if group.is_collapsible else group.count for group in self.groups)

    def by_severity(self, severity: Severity) -> tuple[IssueGroup, ...]:
        return tuple(group for group in self.groups if group.severity is severity)

    @property
    def error_count(self) -> int:
        return sum(g.count for g in self.groups if g.severity is Severity.ERROR)


def summarize(issues: Iterable[Issue]) -> GroupedIssues:
    """Group ``issues`` for display, keeping every issue reachable for fixing and drill-down."""
    return GroupedIssues(groups=group_issues(issues))
