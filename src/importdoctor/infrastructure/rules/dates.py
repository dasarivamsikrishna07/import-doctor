"""Date and time rules (catalog §2.2).

Dates are where business exports hurt most: the same column arrives as ISO, as UK
day-first, and as "Jan 15, 2020" in one file, and 02/03 means different days on different
sides of the Atlantic. These rules separate the three distinct problems — a value that is not
a date, a value that is an impossible date, and a column that cannot be read unambiguously —
because each needs a different response from the user.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import cast

from importdoctor.domain.models.dataset import DatasetChunk
from importdoctor.domain.models.health import Dimension
from importdoctor.domain.models.issue import (
    FixSuggestion,
    Issue,
    Location,
    LocationScope,
    Severity,
)
from importdoctor.domain.rules import predicates as p
from importdoctor.domain.rules.base import (
    BaseAccumulatingRule,
    BaseRule,
    CellUnit,
    ParamSpec,
    RuleContext,
    RuleMetadata,
    RuleScope,
    WorkUnit,
    register,
)
from importdoctor.infrastructure.rules import _params

#: Substrings that name a date column outright.
_DATE_COLUMN_HINTS = ("date", "_at", "_on", "day", "birth", "dob")

#: Whole words that make a column temporal. Matched as tokens, not substrings, so "end" does not
#: fire on "vendor" and "day" does not fire on "payday" by accident.
_DATE_WORDS = frozenset(
    {
        "created",
        "updated",
        "modified",
        "due",
        "expiry",
        "expires",
        "expired",
        "issued",
        "paid",
        "signed",
        "closed",
        "opened",
        "started",
        "ended",
        "hired",
        "joined",
        "terminated",
        "renewal",
        "renewed",
        "effective",
        "timestamp",
        # Deliberately not the bare word "time": "full_time", "part_time" and "time_zone" are
        # ordinary HR and CRM columns that hold nothing resembling a date.
        "since",
        "until",
        "seen",
        "contacted",
    }
)

#: Words that make a column temporal only in combination -- "last_contact" is a date,
#: "last_name" emphatically is not.
_TEMPORAL_QUALIFIERS = frozenset({"last", "next", "previous", "prev", "recent", "latest"})

#: What a qualifier must *not* be paired with. These are the collisions that matter in exactly
#: the HR and CRM exports this product exists to clean.
_NOT_TEMPORAL = frozenset({"name", "names", "initial", "initials", "page", "row", "item", "entry"})


def _is_date_column(name: str) -> bool:
    """Whether a column's name says it holds dates.

    Name-based only: a date column whose name says nothing temporal (``period_3``, ``col_7``)
    is still missed, and the rule's ``columns`` parameter exists so it can be pointed at one.
    """
    lowered = name.lower()
    if any(hint in lowered for hint in _DATE_COLUMN_HINTS):
        return True
    tokens = {token for token in re.split(r"[^a-z0-9]+", lowered) if token}
    if tokens & _DATE_WORDS:
        return True
    return bool(tokens & _TEMPORAL_QUALIFIERS) and not (tokens & _NOT_TEMPORAL)


def _targets(cell: CellUnit, ctx: RuleContext) -> bool:
    configured = _params.columns(ctx)
    return cell.column in configured if configured else _is_date_column(cell.column)


#: Per-column tallies accumulated during the finalize phase.
_AmbiguityState = dict[str, dict[str, int]]


@register.rule
class DateInvalidRule(BaseRule):
    """Flags values shaped like a date that are not real dates."""

    metadata = RuleMetadata(
        rule_id="validity.date_invalid",
        title="Impossible date",
        category=RuleScope.CELL,
        dimension=Dimension.VALIDITY,
        default_severity=Severity.ERROR,
        description="Detects dates that cannot exist, such as 2023-02-30 or 13/13/2020.",
        param_schema={"columns": ParamSpec(type=tuple, default=(), label="Columns")},
    )

    def targets_column(self, column: str, ctx: RuleContext) -> bool:
        configured = _params.columns(ctx)
        return column in configured if configured else _is_date_column(column)

    def evaluate(self, unit: WorkUnit, ctx: RuleContext) -> Iterator[Issue]:
        if not isinstance(unit, CellUnit) or not _targets(unit, ctx):
            return
        text = p.as_text(unit.value)
        if text is None or p.parse_date(text) is not None:
            return
        if not p.looks_like_date(text):
            return  # not a date attempt at all; date_format reports that instead
        yield Issue(
            rule_id=self.rule_id,
            severity=self.metadata.default_severity,
            message="This date cannot exist, so it was probably mistyped.",
            location=Location(LocationScope.CELL, unit.row, unit.column),
        )


@register.rule
class DateFormatRule(BaseRule):
    """Flags dates not already in the target format, offering the normalized form."""

    metadata = RuleMetadata(
        rule_id="validity.date_format",
        title="Date not in the target format",
        category=RuleScope.CELL,
        dimension=Dimension.CONSISTENCY,
        default_severity=Severity.WARNING,
        description="Normalizes dates to one format so the whole column matches.",
        param_schema={
            "target_format": ParamSpec(type=str, default="%Y-%m-%d", label="Target format"),
            "columns": ParamSpec(type=tuple, default=(), label="Columns"),
        },
        has_fixer=True,
    )

    def targets_column(self, column: str, ctx: RuleContext) -> bool:
        configured = _params.columns(ctx)
        return column in configured if configured else _is_date_column(column)

    def evaluate(self, unit: WorkUnit, ctx: RuleContext) -> Iterator[Issue]:
        if not isinstance(unit, CellUnit) or not _targets(unit, ctx):
            return
        text = p.as_text(unit.value)
        if text is None:
            return
        parsed = p.parse_date(text)
        if parsed is None:
            return  # unparseable values belong to date_invalid, not here
        target = _params.text(ctx, "target_format", "%Y-%m-%d")
        if p.has_time_of_day(text) and "%H" not in target and "%I" not in target:
            # A timestamp column is not a badly formatted date column. Rewriting it to a
            # date-only target would silently drop the time, which is worse than the
            # inconsistency being reported.
            return
        normalized = parsed.strftime(target)
        if normalized == text:
            return
        yield Issue(
            rule_id=self.rule_id,
            severity=self.metadata.default_severity,
            message="This date is written in a different format from the target.",
            location=Location(LocationScope.CELL, unit.row, unit.column),
            suggested_fix=FixSuggestion(
                fixer_id=self.rule_id,
                label=f"Rewrite as {normalized}",
                preview_value=normalized,
            ),
        )


@register.rule
class DateRangeSanityRule(BaseRule):
    """Flags dates outside a plausible window."""

    metadata = RuleMetadata(
        rule_id="validity.date_range_sanity",
        title="Implausible date",
        category=RuleScope.CELL,
        dimension=Dimension.ACCURACY,
        default_severity=Severity.INFO,
        description="Detects dates far outside a plausible window, such as year 1900.",
        param_schema={
            "min_year": ParamSpec(type=int, default=1900, label="Earliest year"),
            "max_year": ParamSpec(type=int, default=2100, label="Latest year"),
            "columns": ParamSpec(type=tuple, default=(), label="Columns"),
        },
    )

    def targets_column(self, column: str, ctx: RuleContext) -> bool:
        configured = _params.columns(ctx)
        return column in configured if configured else _is_date_column(column)

    def evaluate(self, unit: WorkUnit, ctx: RuleContext) -> Iterator[Issue]:
        if not isinstance(unit, CellUnit) or not _targets(unit, ctx):
            return
        text = p.as_text(unit.value)
        if text is None:
            return
        parsed = p.parse_date(text)
        if parsed is None:
            return
        low = _params.integer(ctx, "min_year", 1900)
        high = _params.integer(ctx, "max_year", 2100)
        if low <= parsed.year <= high:
            return
        yield Issue(
            rule_id=self.rule_id,
            severity=self.metadata.default_severity,
            message=f"The year {parsed.year} is outside the expected range.",
            location=Location(LocationScope.CELL, unit.row, unit.column),
        )


@register.rule
class TimeFormatRule(BaseRule):
    """Flags times not in the canonical 24-hour form."""

    metadata = RuleMetadata(
        rule_id="validity.time_format",
        title="Inconsistent time format",
        category=RuleScope.CELL,
        dimension=Dimension.CONSISTENCY,
        default_severity=Severity.INFO,
        description="Normalizes times to 24-hour HH:MM:SS.",
        param_schema={"columns": ParamSpec(type=tuple, default=(), label="Columns")},
        has_fixer=True,
        default_enabled=False,
    )

    def applies_to(self, ctx: RuleContext) -> bool:
        return bool(_params.columns(ctx))

    def targets_column(self, column: str, ctx: RuleContext) -> bool:
        return column in _params.columns(ctx)

    def evaluate(self, unit: WorkUnit, ctx: RuleContext) -> Iterator[Issue]:
        if not isinstance(unit, CellUnit) or unit.column not in _params.columns(ctx):
            return
        text = p.as_text(unit.value)
        if text is None:
            return
        canonical = p.parse_time_of_day(text)
        if canonical is None or canonical == text:
            return
        yield Issue(
            rule_id=self.rule_id,
            severity=self.metadata.default_severity,
            message="This time is written in a different format from the rest.",
            location=Location(LocationScope.CELL, unit.row, unit.column),
            suggested_fix=FixSuggestion(
                fixer_id=self.rule_id, label=f"Rewrite as {canonical}", preview_value=canonical
            ),
        )


@register.rule
class DateAmbiguousRule(BaseAccumulatingRule):
    """Reports a column whose day/month order genuinely cannot be determined.

    A COLUMN-scoped judgement that needs the whole column: 03/04/2020 alone is unreadable, but
    a single 25/12/2020 elsewhere in the column settles it as day-first. Only when every value
    has both parts <= 12 is the column truly ambiguous — and then no automatic fix is safe,
    because guessing silently swaps real dates.
    """

    metadata = RuleMetadata(
        rule_id="validity.date_ambiguous",
        title="Ambiguous day/month order",
        category=RuleScope.COLUMN,
        dimension=Dimension.VALIDITY,
        default_severity=Severity.WARNING,
        description="Detects date columns where day-first and month-first both fit.",
        param_schema={"columns": ParamSpec(type=tuple, default=(), label="Columns")},
    )

    def new_state(self) -> object:
        return {}

    def observe(self, chunk: DatasetChunk, state: object, ctx: RuleContext) -> None:
        counts_by_column = cast(_AmbiguityState, state)
        configured = _params.columns(ctx)
        for column, values in chunk.data.items():
            if configured:
                if column not in configured:
                    continue
            elif not _is_date_column(column):
                continue
            seen = counts_by_column.setdefault(column, {"slashed": 0, "ambiguous": 0})
            for value in values:
                text = p.as_text(value)
                if text is None:
                    continue
                parts = _slash_parts(text)
                if parts is None:
                    continue
                seen["slashed"] += 1
                if parts[0] <= 12 and parts[1] <= 12:
                    seen["ambiguous"] += 1

    def finalize(self, state: object, ctx: RuleContext) -> Iterator[Issue]:
        counts_by_column = cast(_AmbiguityState, state)
        for column in sorted(counts_by_column):
            counts = counts_by_column[column]
            if counts["slashed"] == 0 or counts["slashed"] != counts["ambiguous"]:
                continue
            yield Issue(
                rule_id=self.rule_id,
                severity=self.metadata.default_severity,
                message=(
                    "Every date in this column fits both day/month and month/day, so the "
                    "order cannot be determined from the data. Please confirm it."
                ),
                location=Location(LocationScope.COLUMN, column=column),
            )


def _slash_parts(text: str) -> tuple[int, int] | None:
    """The first two numeric components of a separated date, or ``None``."""
    pieces = text.strip().replace("-", "/").replace(".", "/").split("/")
    if len(pieces) != 3:
        return None
    try:
        return int(pieces[0]), int(pieces[1])
    except ValueError:
        return None
