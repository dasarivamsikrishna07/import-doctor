"""Uniqueness rules (catalog §3) — the first true CROSS_ROW family.

A duplicate is unknowable from a single row: the second occurrence is what makes the first one
a duplicate. These rules therefore accumulate keys across every chunk and report once the last
row has passed, which is exactly the finalize phase the engine provides.

Memory is proportional to the number of *distinct* keys, not to rows. Each key stores only the
first row it was seen at plus a count, so a file of a million unique ids costs a million small
entries rather than a million rows; a file with heavy duplication costs far less.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from typing import cast

from importdoctor.domain.models.dataset import DatasetChunk
from importdoctor.domain.models.health import Dimension
from importdoctor.domain.models.issue import Issue, Location, LocationScope, Severity
from importdoctor.domain.rules import predicates as p
from importdoctor.domain.rules.base import (
    BaseAccumulatingRule,
    ParamSpec,
    RuleContext,
    RuleMetadata,
    RuleScope,
    register,
)
from importdoctor.domain.types import CellValue
from importdoctor.infrastructure.rules import _params

#: key -> (first row it appeared on, how many times it has appeared)
_KeyCounts = dict[str, tuple[int, int]]


def _normalized(value: CellValue, *, fold: bool) -> str:
    text = p.as_text(value)
    if text is None:
        return ""
    return text.casefold() if fold else text


def _record(counts: _KeyCounts, key: str, row: int) -> None:
    seen = counts.get(key)
    counts[key] = (row, 1) if seen is None else (seen[0], seen[1] + 1)


def _row_values(chunk: DatasetChunk, offset: int, columns: Sequence[str]) -> list[CellValue]:
    return [chunk.data[column][offset] for column in columns if column in chunk.data]


@register.rule
class ColumnUniqueRule(BaseAccumulatingRule):
    """Flags repeated values in a column declared unique."""

    metadata = RuleMetadata(
        rule_id="uniqueness.column_unique",
        title="Duplicate value in a unique column",
        category=RuleScope.CROSS_ROW,
        dimension=Dimension.UNIQUENESS,
        default_severity=Severity.ERROR,
        description="Checks that a key column holds each value only once.",
        param_schema={
            "columns": ParamSpec(type=tuple, default=(), label="Unique columns"),
            "case_insensitive": ParamSpec(type=bool, default=False, label="Ignore case"),
        },
        default_enabled=False,
    )

    def applies_to(self, ctx: RuleContext) -> bool:
        return bool(_params.columns(ctx))

    def new_state(self) -> object:
        return {}

    def observe(self, chunk: DatasetChunk, state: object, ctx: RuleContext) -> None:
        per_column = cast(dict[str, _KeyCounts], state)
        fold = _params.flag(ctx, "case_insensitive", False)
        for column in _params.columns(ctx):
            values = chunk.data.get(column)
            if values is None:
                continue
            counts = per_column.setdefault(column, {})
            for offset, value in enumerate(values):
                key = _normalized(value, fold=fold)
                if key:  # an empty cell is completeness's problem, not uniqueness's
                    _record(counts, key, chunk.start_row + offset)

    def finalize(self, state: object, ctx: RuleContext) -> Iterator[Issue]:
        per_column = cast(dict[str, _KeyCounts], state)
        for column in sorted(per_column):
            counts = per_column[column]
            for key in sorted(counts):
                row, times = counts[key]
                if times < 2:
                    continue
                yield Issue(
                    rule_id=self.rule_id,
                    severity=self.metadata.default_severity,
                    message=f"This value appears {times} times, but the column must be unique.",
                    location=Location(LocationScope.CELL, row, column),
                )


@register.rule
class DuplicateKeyRule(BaseAccumulatingRule):
    """Flags rows repeating a composite business key."""

    metadata = RuleMetadata(
        rule_id="uniqueness.duplicate_key",
        title="Duplicate composite key",
        category=RuleScope.CROSS_ROW,
        dimension=Dimension.UNIQUENESS,
        default_severity=Severity.ERROR,
        description="Checks that a combination of columns identifies each row only once.",
        param_schema={
            "key_columns": ParamSpec(type=tuple, default=(), label="Key columns"),
            "normalize": ParamSpec(type=bool, default=True, label="Ignore case and spacing"),
        },
        default_enabled=False,
    )

    def applies_to(self, ctx: RuleContext) -> bool:
        return len(_params.columns(ctx, "key_columns")) > 0

    def new_state(self) -> object:
        return {}

    def observe(self, chunk: DatasetChunk, state: object, ctx: RuleContext) -> None:
        counts = cast(_KeyCounts, state)
        columns = _params.columns(ctx, "key_columns")
        fold = _params.flag(ctx, "normalize", True)
        for offset in range(chunk.n_rows):
            parts = [_normalized(value, fold=fold) for value in _row_values(chunk, offset, columns)]
            if not parts or all(part == "" for part in parts):
                continue
            _record(counts, "\x1f".join(parts), chunk.start_row + offset)

    def finalize(self, state: object, ctx: RuleContext) -> Iterator[Issue]:
        counts = cast(_KeyCounts, state)
        columns = _params.columns(ctx, "key_columns")
        label = ", ".join(columns)
        for key in sorted(counts):
            row, times = counts[key]
            if times < 2:
                continue
            yield Issue(
                rule_id=self.rule_id,
                severity=self.metadata.default_severity,
                message=f"{times} rows share the same {label}.",
                location=Location(LocationScope.ROW, row=row),
            )


@register.rule
class DuplicateRowExactRule(BaseAccumulatingRule):
    """Flags rows identical across every column."""

    metadata = RuleMetadata(
        rule_id="uniqueness.duplicate_row_exact",
        title="Duplicate row",
        category=RuleScope.CROSS_ROW,
        dimension=Dimension.UNIQUENESS,
        default_severity=Severity.WARNING,
        description="Detects rows repeated in full.",
        param_schema={
            "ignore_columns": ParamSpec(type=tuple, default=(), label="Columns to ignore")
        },
        # Off by default on measured evidence. This is the only rule whose cost scales with
        # row count rather than issue count: it holds one key per distinct row, and on a
        # 200,000-row export that measured 107MB — for zero findings, since the file had no
        # duplicate rows. The product already ships a dedicated duplicate-detection flow, so
        # paying that on every validation by default buys nothing. Tick it on when the file
        # is one you expect duplicates in.
        default_enabled=False,
    )

    def new_state(self) -> object:
        return {}

    def observe(self, chunk: DatasetChunk, state: object, ctx: RuleContext) -> None:
        counts = cast(_KeyCounts, state)
        ignored = set(_params.columns(ctx, "ignore_columns"))
        columns = [name for name in chunk.data if name not in ignored]
        for offset in range(chunk.n_rows):
            parts = [_normalized(chunk.data[name][offset], fold=False) for name in columns]
            if all(part == "" for part in parts):
                continue  # an empty row is completeness's problem
            _record(counts, "\x1f".join(parts), chunk.start_row + offset)

    def finalize(self, state: object, ctx: RuleContext) -> Iterator[Issue]:
        counts = cast(_KeyCounts, state)
        for key in sorted(counts):
            row, times = counts[key]
            if times < 2:
                continue
            yield Issue(
                rule_id=self.rule_id,
                severity=self.metadata.default_severity,
                message=f"This row appears {times} times in the file.",
                location=Location(LocationScope.ROW, row=row),
            )


@register.rule
class CrossFieldDuplicateRule(BaseAccumulatingRule):
    """Flags the same entity appearing under different identifiers.

    The signature of a merge problem: two rows agree on something that identifies a person or
    company — an email, a tax id — while their primary keys differ. Reported as INFO because it
    is a question for the user, not a defect the tool can settle.
    """

    metadata = RuleMetadata(
        rule_id="uniqueness.cross_field_dup",
        title="Same entity under different ids",
        category=RuleScope.CROSS_ROW,
        dimension=Dimension.UNIQUENESS,
        default_severity=Severity.INFO,
        description="Detects rows that match on an identifying field but differ by key.",
        param_schema={
            "match_columns": ParamSpec(type=tuple, default=(), label="Identifying columns"),
            "id_column": ParamSpec(type=str, default="", label="Key column"),
        },
        default_enabled=False,
    )

    def applies_to(self, ctx: RuleContext) -> bool:
        return bool(_params.columns(ctx, "match_columns")) and bool(ctx.params.get("id_column"))

    def new_state(self) -> object:
        return {}

    def observe(self, chunk: DatasetChunk, state: object, ctx: RuleContext) -> None:
        seen = cast(dict[str, tuple[int, set[str]]], state)
        match_columns = _params.columns(ctx, "match_columns")
        id_column = _params.text(ctx, "id_column", "")
        if id_column not in chunk.data:
            return
        for offset in range(chunk.n_rows):
            parts = [
                _normalized(value, fold=True) for value in _row_values(chunk, offset, match_columns)
            ]
            if not parts or all(part == "" for part in parts):
                continue
            key = "\x1f".join(parts)
            identifier = _normalized(chunk.data[id_column][offset], fold=True)
            row, identifiers = seen.get(key, (chunk.start_row + offset, set()))
            identifiers.add(identifier)
            seen[key] = (row, identifiers)

    def finalize(self, state: object, ctx: RuleContext) -> Iterator[Issue]:
        seen = cast(dict[str, tuple[int, set[str]]], state)
        label = ", ".join(_params.columns(ctx, "match_columns"))
        id_column = _params.text(ctx, "id_column", "")
        for key in sorted(seen):
            row, identifiers = seen[key]
            if len(identifiers) < 2:
                continue
            yield Issue(
                rule_id=self.rule_id,
                severity=self.metadata.default_severity,
                message=(
                    f"Rows sharing this {label} carry {len(identifiers)} different "
                    f"{id_column} values, so they may be the same entity recorded twice."
                ),
                location=Location(LocationScope.ROW, row=row),
            )
