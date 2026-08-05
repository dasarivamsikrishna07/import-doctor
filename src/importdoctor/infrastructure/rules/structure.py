"""Structure and per-column consistency rules (catalog §4.3 and §5).

Two kinds of judgement live here. Structural checks are about the shape of the file — header
names, row widths — and are DATASET- or ROW-scoped. The rest are column statistics: a value is
only anomalous relative to its column, so these are full-pass COLUMN rules that build a profile
as the data streams by and report once at the end.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import cast

from importdoctor.domain.models.dataset import DatasetChunk
from importdoctor.domain.models.health import Dimension
from importdoctor.domain.models.issue import Issue, Location, LocationScope, Severity
from importdoctor.domain.rules import predicates as p
from importdoctor.domain.rules.base import (
    BaseAccumulatingRule,
    BaseRule,
    ParamSpec,
    RowUnit,
    RuleContext,
    RuleMetadata,
    RuleScope,
    WorkUnit,
    register,
)
from importdoctor.infrastructure.rules import _params


@register.rule
class RowWidthRule(BaseRule):
    """Flags rows whose populated width disagrees with the header."""

    metadata = RuleMetadata(
        rule_id="structure.column_count",
        title="Row does not match the header",
        category=RuleScope.ROW,
        dimension=Dimension.CONSISTENCY,
        default_severity=Severity.ERROR,
        description="Detects rows with more or fewer fields than the header declares.",
        param_schema={"expected": ParamSpec(type=int, default=None, label="Expected fields")},
        default_enabled=False,
    )

    def applies_to(self, ctx: RuleContext) -> bool:
        return ctx.params.get("expected") is not None

    def evaluate(self, unit: WorkUnit, ctx: RuleContext) -> Iterator[Issue]:
        if not isinstance(unit, RowUnit) or not unit.values:
            return
        expected = _params.integer(ctx, "expected", len(unit.values))
        actual = len(unit.values)
        if actual == expected:
            return
        yield Issue(
            rule_id=self.rule_id,
            severity=self.metadata.default_severity,
            message=f"This row has {actual} fields; the header declares {expected}.",
            location=Location(LocationScope.ROW, row=unit.row),
        )


@register.rule
class DuplicateHeaderRule(BaseAccumulatingRule):
    """Reports header names that repeat after de-duplication suffixes are stripped."""

    metadata = RuleMetadata(
        rule_id="structure.duplicate_header",
        title="Duplicate column name",
        category=RuleScope.DATASET,
        dimension=Dimension.CONSISTENCY,
        default_severity=Severity.WARNING,
        description="Detects two columns that started with the same header name.",
    )

    def new_state(self) -> object:
        return {"names": []}

    def observe(self, chunk: DatasetChunk, state: object, ctx: RuleContext) -> None:
        holder = cast(dict[str, list[str]], state)
        if not holder["names"]:
            holder["names"] = list(chunk.data)

    def finalize(self, state: object, ctx: RuleContext) -> Iterator[Issue]:
        holder = cast(dict[str, list[str]], state)
        # The parser has already disambiguated repeats to name, name_2, name_3; recovering the
        # original tells the user their source file had a duplicate, which is the real problem.
        bases: dict[str, int] = {}
        for name in holder["names"]:
            base = name.rsplit("_", 1)[0] if _has_numeric_suffix(name) else name
            bases[base] = bases.get(base, 0) + 1
        for base in sorted(bases):
            if bases[base] < 2:
                continue
            yield Issue(
                rule_id=self.rule_id,
                severity=self.metadata.default_severity,
                message=(
                    f"The source file has {bases[base]} columns named {base!r}; they were "
                    "renamed so both could be imported."
                ),
                location=Location(LocationScope.DATASET),
            )


def _has_numeric_suffix(name: str) -> bool:
    head, _, tail = name.rpartition("_")
    return bool(head) and tail.isdigit()


@register.rule
class EmptyHeaderRule(BaseAccumulatingRule):
    """Reports columns that arrived without a header name."""

    metadata = RuleMetadata(
        rule_id="structure.empty_header",
        title="Unnamed column",
        category=RuleScope.DATASET,
        dimension=Dimension.CONSISTENCY,
        default_severity=Severity.WARNING,
        description="Detects columns whose header was blank in the source file.",
    )

    def new_state(self) -> object:
        return {"names": []}

    def observe(self, chunk: DatasetChunk, state: object, ctx: RuleContext) -> None:
        holder = cast(dict[str, list[str]], state)
        if not holder["names"]:
            holder["names"] = list(chunk.data)

    def finalize(self, state: object, ctx: RuleContext) -> Iterator[Issue]:
        holder = cast(dict[str, list[str]], state)
        for name in holder["names"]:
            # The parser names a blank header column_<n>; that generated name is the signal.
            if not name.startswith("column_") or not name[len("column_") :].isdigit():
                continue
            yield Issue(
                rule_id=self.rule_id,
                severity=self.metadata.default_severity,
                message=(
                    f"This column had no name in the source file and was called {name!r} "
                    "so it could be imported."
                ),
                location=Location(LocationScope.COLUMN, column=name),
            )


@register.rule
class TypePerColumnRule(BaseAccumulatingRule):
    """Reports a column that is mostly one type with a few stray values of another."""

    metadata = RuleMetadata(
        rule_id="consistency.type_per_column",
        title="Mixed types in one column",
        category=RuleScope.COLUMN,
        dimension=Dimension.CONSISTENCY,
        default_severity=Severity.WARNING,
        description="Detects a numeric column holding stray text, or the reverse.",
        param_schema={
            "dominant_threshold": ParamSpec(
                type=float, default=0.95, minimum=0.5, maximum=1.0, label="Dominance threshold"
            )
        },
    )

    def new_state(self) -> object:
        return {}

    def observe(self, chunk: DatasetChunk, state: object, ctx: RuleContext) -> None:
        tallies = cast(dict[str, dict[str, int]], state)
        for column, values in chunk.data.items():
            counts = tallies.setdefault(column, {"numeric": 0, "text": 0})
            for value in values:
                text = p.as_text(value)
                if text is None:
                    continue
                counts["numeric" if p.is_numeric(text) else "text"] += 1

    def finalize(self, state: object, ctx: RuleContext) -> Iterator[Issue]:
        tallies = cast(dict[str, dict[str, int]], state)
        threshold = _params.number(ctx, "dominant_threshold") or 0.95
        for column in sorted(tallies):
            counts = tallies[column]
            total = counts["numeric"] + counts["text"]
            if total == 0:
                continue
            dominant = max(counts, key=lambda key: counts[key])
            share = counts[dominant] / total
            minority = total - counts[dominant]
            # A column that is *entirely* one type is fine; so is one with no clear majority,
            # which is a free-text column rather than a damaged numeric one.
            if minority == 0 or share < threshold:
                continue
            other = "text" if dominant == "numeric" else "numeric"
            yield Issue(
                rule_id=self.rule_id,
                severity=self.metadata.default_severity,
                message=(
                    f"This column is {share:.0%} {dominant}, but {minority} value(s) are "
                    f"{other}. Those values will not convert."
                ),
                location=Location(LocationScope.COLUMN, column=column),
            )


@register.rule
class SuspiciousDefaultRule(BaseAccumulatingRule):
    """Reports a placeholder value repeated so often it is clearly a default, not data."""

    metadata = RuleMetadata(
        rule_id="accuracy.suspicious_default",
        title="Over-represented default value",
        category=RuleScope.COLUMN,
        dimension=Dimension.ACCURACY,
        default_severity=Severity.INFO,
        description="Detects a single value filling most of a column, such as 0 or 1900-01-01.",
        param_schema={
            "freq_threshold": ParamSpec(
                type=float, default=0.5, minimum=0.1, maximum=1.0, label="Share of the column"
            ),
            "tokens": ParamSpec(type=tuple, default=(), label="Values to watch"),
        },
    )

    def new_state(self) -> object:
        return {}

    def observe(self, chunk: DatasetChunk, state: object, ctx: RuleContext) -> None:
        tallies = cast(dict[str, dict[str, int]], state)
        watched = {token.casefold() for token in _params.columns(ctx, "tokens")} or _DEFAULT_TOKENS
        for column, values in chunk.data.items():
            counts = tallies.setdefault(column, {"__total__": 0})
            for value in values:
                text = p.as_text(value)
                if text is None:
                    continue
                counts["__total__"] += 1
                folded = text.casefold()
                if folded in watched:
                    counts[folded] = counts.get(folded, 0) + 1

    def finalize(self, state: object, ctx: RuleContext) -> Iterator[Issue]:
        tallies = cast(dict[str, dict[str, int]], state)
        threshold = _params.number(ctx, "freq_threshold") or 0.5
        for column in sorted(tallies):
            counts = tallies[column]
            total = counts.get("__total__", 0)
            if total == 0:
                continue
            for token in sorted(k for k in counts if k != "__total__"):
                share = counts[token] / total
                if share < threshold:
                    continue
                yield Issue(
                    rule_id=self.rule_id,
                    severity=self.metadata.default_severity,
                    message=(
                        f"{share:.0%} of this column is {token!r}, which usually means a "
                        "default was written where real data was missing."
                    ),
                    location=Location(LocationScope.COLUMN, column=column),
                )


#: Values that are almost always a filled-in default rather than a measurement.
_DEFAULT_TOKENS = frozenset(
    {"0", "1900-01-01", "1970-01-01", "0000-00-00", "test", "sample", "xxx", "none", "n/a"}
)


@register.rule
class NumericOutlierRule(BaseAccumulatingRule):
    """Reports numeric values far outside the body of their column.

    Uses the interquartile range rather than standard deviation: IQR is not itself dragged
    around by the outliers it is meant to find, and needs no assumption that the column is
    normally distributed — which business data rarely is.
    """

    metadata = RuleMetadata(
        rule_id="accuracy.numeric_outlier",
        title="Numeric outlier",
        category=RuleScope.COLUMN,
        dimension=Dimension.ACCURACY,
        default_severity=Severity.INFO,
        description="Detects values far outside the normal range of their column.",
        param_schema={
            "k": ParamSpec(type=float, default=3.0, minimum=1.0, label="IQR multiplier"),
            "min_values": ParamSpec(type=int, default=20, label="Minimum values to judge"),
            "columns": ParamSpec(type=tuple, default=(), label="Columns"),
        },
        default_enabled=False,
    )

    def applies_to(self, ctx: RuleContext) -> bool:
        return bool(_params.columns(ctx))

    def new_state(self) -> object:
        return {}

    def observe(self, chunk: DatasetChunk, state: object, ctx: RuleContext) -> None:
        samples = cast(dict[str, list[tuple[float, int]]], state)
        for column in _params.columns(ctx):
            values = chunk.data.get(column)
            if values is None:
                continue
            collected = samples.setdefault(column, [])
            for offset, value in enumerate(values):
                text = p.as_text(value)
                if text is None:
                    continue
                number = p.parse_number(text)
                if number is not None:
                    collected.append((number, chunk.start_row + offset))

    def finalize(self, state: object, ctx: RuleContext) -> Iterator[Issue]:
        samples = cast(dict[str, list[tuple[float, int]]], state)
        multiplier = _params.number(ctx, "k") or 3.0
        minimum = _params.integer(ctx, "min_values", 20)
        for column in sorted(samples):
            points = samples[column]
            if len(points) < minimum:
                continue  # too few values for "unusual" to mean anything
            ordered = sorted(number for number, _ in points)
            low_quartile = _quantile(ordered, 0.25)
            high_quartile = _quantile(ordered, 0.75)
            spread = high_quartile - low_quartile
            if spread == 0:
                continue
            floor = low_quartile - multiplier * spread
            ceiling = high_quartile + multiplier * spread
            for number, row in sorted(points, key=lambda pair: (pair[1], pair[0])):
                if floor <= number <= ceiling:
                    continue
                yield Issue(
                    rule_id=self.rule_id,
                    severity=self.metadata.default_severity,
                    message=(
                        f"{number:g} sits far outside the usual range of this column "
                        f"({floor:g} to {ceiling:g})."
                    ),
                    location=Location(LocationScope.CELL, row, column),
                )


def _quantile(ordered: list[float], fraction: float) -> float:
    """Linear-interpolated quantile of an already-sorted list."""
    if not ordered:
        return 0.0
    if len(ordered) == 1:
        return ordered[0]
    position = fraction * (len(ordered) - 1)
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    weight = position - lower
    return ordered[lower] * (1 - weight) + ordered[upper] * weight
