"""Tests for the execution planner and rule engine run loop."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from typing import cast

import pytest

from importdoctor.application.engine.execution_plan import build_plan
from importdoctor.application.engine.rule_engine import RuleEngine
from importdoctor.domain.errors import OperationCancelled
from importdoctor.domain.models.dataset import DatasetChunk
from importdoctor.domain.models.health import Dimension
from importdoctor.domain.models.issue import Issue, Location, LocationScope, Severity
from importdoctor.domain.rules.base import (
    BaseAccumulatingRule,
    BaseRule,
    CellUnit,
    ColumnUnit,
    RowUnit,
    RuleContext,
    RuleMetadata,
    RuleScope,
    WorkUnit,
)
from importdoctor.domain.types import CellValue
from importdoctor.infrastructure.rules.whitespace import TrimWhitespaceRule
from tests.fakes.fake_dataset import FakeDataset
from tests.fakes.fake_ports import AlwaysCancel, NeverCancel


class _RowWidthRule(BaseRule):
    metadata = RuleMetadata(
        rule_id="structure.row",
        title="Row rule",
        category=RuleScope.ROW,
        dimension=Dimension.CONSISTENCY,
        default_severity=Severity.INFO,
        description="emits one info issue per row",
    )

    def evaluate(self, unit: WorkUnit, ctx: RuleContext) -> Iterator[Issue]:
        if isinstance(unit, RowUnit):
            yield Issue(
                rule_id=self.rule_id,
                severity=Severity.INFO,
                message="row seen",
                location=Location(LocationScope.ROW, row=unit.row),
            )


class _DatasetRule(BaseRule):
    metadata = RuleMetadata(
        rule_id="structure.dataset",
        title="Dataset rule",
        category=RuleScope.DATASET,
        dimension=Dimension.CONSISTENCY,
        default_severity=Severity.INFO,
        description="full-pass rule",
    )

    def evaluate(self, unit: WorkUnit, ctx: RuleContext) -> Iterator[Issue]:
        return iter(())


def test_build_plan_partitions_by_scope() -> None:
    plan = build_plan((_DatasetRule(), TrimWhitespaceRule(), _RowWidthRule()))
    streaming_ids = {r.rule_id for r in plan.streaming}
    finalize_ids = {r.rule_id for r in plan.finalize}
    assert streaming_ids == {"whitespace.trim", "structure.row"}
    assert finalize_ids == {"structure.dataset"}


def test_run_collects_cell_issues_and_results() -> None:
    ds = FakeDataset(["name"], [[" a "], ["b"], ["c "]])
    report = RuleEngine().run(ds, (TrimWhitespaceRule(),), NeverCancel())
    assert len(report.issues) == 2  # rows 0 and 2 have trailing/leading space
    result = next(r for r in report.rule_results if r.rule_id == "whitespace.trim")
    assert result.warnings == 2
    assert result.affected_rows == 2
    assert result.evaluated_rows == 3
    assert result.passed == 1
    assert result.dimension is Dimension.CONSISTENCY


def test_run_feeds_row_units() -> None:
    ds = FakeDataset(["a", "b"], [[1, 2], [3, 4]])
    report = RuleEngine().run(ds, (_RowWidthRule(),), NeverCancel())
    assert len(report.issues) == 2
    assert {i.location.row for i in report.issues} == {0, 1}


def test_run_streams_batches() -> None:
    ds = FakeDataset(["name"], [[" x "] for _ in range(10)])
    batches: list[int] = []
    RuleEngine().run(
        ds,
        (TrimWhitespaceRule(),),
        NeverCancel(),
        on_batch=lambda batch: batches.append(len(batch)),
        batch_size=3,
    )
    assert sum(batches) == 10
    assert len(batches) >= 3  # flushed in multiple batches


def test_run_honors_cancellation() -> None:
    ds = FakeDataset(["name"], [[" x "]])
    with pytest.raises(OperationCancelled):
        RuleEngine().run(ds, (TrimWhitespaceRule(),), AlwaysCancel())


def test_run_passes_params_to_rule() -> None:
    from importdoctor.infrastructure.rules.completeness import RequiredFieldRule

    ds = FakeDataset(["email"], [[""], ["a@b.com"]])
    report = RuleEngine().run(
        ds,
        (RequiredFieldRule(),),
        NeverCancel(),
        params_by_rule={"completeness.required_missing": {"required_columns": ("email",)}},
    )
    assert len(report.issues) == 1
    assert report.issues[0].severity is Severity.ERROR


class _ColumnWidthRule(BaseRule):
    """A COLUMN-scoped rule: sees one column's slice of each chunk."""

    metadata = RuleMetadata(
        rule_id="consistency.column_seen",
        title="Column rule",
        category=RuleScope.COLUMN,
        dimension=Dimension.CONSISTENCY,
        default_severity=Severity.INFO,
        description="emits one info issue per column slice",
    )

    def evaluate(self, unit: WorkUnit, ctx: RuleContext) -> Iterator[Issue]:
        if isinstance(unit, ColumnUnit):
            yield Issue(
                rule_id=self.rule_id,
                severity=Severity.INFO,
                message=f"{unit.column}:{len(unit.values)}@{unit.start_row}",
                location=Location(LocationScope.COLUMN, column=unit.column),
            )


class _DuplicateValueRule(BaseAccumulatingRule):
    """A CROSS_ROW rule: only the whole dataset can tell whether a value repeats."""

    metadata = RuleMetadata(
        rule_id="uniqueness.repeat",
        title="Repeated value",
        category=RuleScope.CROSS_ROW,
        dimension=Dimension.UNIQUENESS,
        default_severity=Severity.ERROR,
        description="reports values seen more than once in column 'name'",
    )

    def new_state(self) -> object:
        return {}

    def observe(self, chunk: DatasetChunk, state: object, ctx: RuleContext) -> None:
        seen = cast(dict[str, list[int]], state)
        for offset, value in enumerate(chunk.data.get("name", ())):
            seen.setdefault(str(value), []).append(chunk.start_row + offset)

    def finalize(self, state: object, ctx: RuleContext) -> Iterator[Issue]:
        seen = cast(dict[str, list[int]], state)
        for value, rows in sorted(seen.items()):
            if len(rows) > 1:
                yield Issue(
                    rule_id=self.rule_id,
                    severity=Severity.ERROR,
                    message=f"{value} appears {len(rows)} times",
                    location=Location(LocationScope.CELL, row=rows[-1], column="name"),
                )


def _people() -> FakeDataset:
    return FakeDataset(["name"], [["alice"], ["bob"], ["alice"], ["carol"]])


def test_column_scoped_rules_now_execute() -> None:
    """COLUMN rules used to be planned and then silently skipped."""
    report = RuleEngine().run(_people(), (_ColumnWidthRule(),), NeverCancel())

    assert [i.message for i in report.issues] == ["name:4@0"]


def test_cross_row_rule_reports_at_finalize() -> None:
    """A duplicate is only knowable once every chunk has been seen."""
    report = RuleEngine().run(_people(), (_DuplicateValueRule(),), NeverCancel())

    assert [i.message for i in report.issues] == ["alice appears 2 times"]
    assert report.issues[0].location.row == 2


def test_cross_row_rule_spans_chunk_boundaries() -> None:
    """The two 'alice' rows land in different chunks, so per-chunk state would miss them."""
    report = RuleEngine().run(_people(), (_DuplicateValueRule(),), NeverCancel(), chunk_rows=1)

    assert [i.message for i in report.issues] == ["alice appears 2 times"]


def test_finalize_rules_appear_in_rule_results() -> None:
    """Health scoring reads rule_results, so finalize rules must be summarised there too."""
    report = RuleEngine().run(_people(), (_DuplicateValueRule(),), NeverCancel())

    ids = [r.rule_id for r in report.rule_results]
    assert "uniqueness.repeat" in ids
    assert next(r for r in report.rule_results if r.rule_id == "uniqueness.repeat").failures == 1


class _CountingDataset(FakeDataset):
    """Counts how many times the engine iterates the dataset."""

    def __init__(self, columns: Sequence[str], rows: Sequence[Sequence[CellValue]]) -> None:
        super().__init__(columns, rows)
        self.chunk_passes = 0

    def chunks(self, size: int) -> Iterator[DatasetChunk]:
        self.chunk_passes += 1
        yield from super().chunks(size)


def test_streaming_and_finalize_rules_run_in_one_pass() -> None:
    counting = _CountingDataset(["name"], [["alice"], ["bob"], ["alice"], ["carol"]])

    RuleEngine().run(counting, (_ColumnWidthRule(), _DuplicateValueRule()), NeverCancel())

    assert counting.chunk_passes == 1  # adding finalize rules must not re-read the dataset


def test_cancellation_during_finalize_raises() -> None:
    with pytest.raises(OperationCancelled):
        RuleEngine().run(_people(), (_DuplicateValueRule(),), AlwaysCancel())


class _CancelAfterFirstChunk:
    """Allows the streaming pass to finish, then cancels before finalize reports."""

    def __init__(self) -> None:
        self._checks = 0

    def is_cancelled(self) -> bool:
        self._checks += 1
        return self._checks > 1

    def cancel(self) -> None:
        pass


def test_plan_exposes_the_partitioned_rules() -> None:
    plan = RuleEngine().plan((_DuplicateValueRule(), _ColumnWidthRule()))

    assert [r.rule_id for r in plan.streaming] == ["consistency.column_seen"]
    assert [r.rule_id for r in plan.finalize] == ["uniqueness.repeat"]


def test_cancelling_between_streaming_and_finalize_raises() -> None:
    """Finalize can be the expensive half, so it has its own cancellation check."""
    with pytest.raises(OperationCancelled):
        RuleEngine().run(_people(), (_DuplicateValueRule(),), _CancelAfterFirstChunk())


def test_finalize_issues_are_streamed_in_batches() -> None:
    """A finalize rule can emit thousands of issues; they must flush like streaming ones."""
    rows = [[f"name{i % 50}"] for i in range(200)]
    batches: list[int] = []

    RuleEngine().run(
        FakeDataset(["name"], rows),
        (_DuplicateValueRule(),),
        NeverCancel(),
        on_batch=lambda batch: batches.append(len(batch)),
        batch_size=10,
    )

    assert sum(batches) == 50  # one issue per repeated value
    assert len(batches) > 1  # flushed progressively rather than all at the end


def test_column_rules_are_routed_by_capability_not_scope_alone() -> None:
    """A COLUMN rule goes to whichever phase it has the methods for.

    COLUMN is a streaming scope, but a rule needing the whole column before it can judge
    implements the accumulating protocol instead. Routing on scope alone would plan it into
    the streaming phase and then call an evaluate() it does not have.
    """
    from importdoctor.infrastructure.rules.dates import DateAmbiguousRule, DateFormatRule

    plan = build_plan((DateAmbiguousRule(), DateFormatRule()))

    assert [r.rule_id for r in plan.streaming] == ["validity.date_format"]
    assert [r.rule_id for r in plan.finalize] == ["validity.date_ambiguous"]


class _EmailOnlyRule(BaseRule):
    """A rule that only ever looks at one column, and counts what it is shown."""

    metadata = RuleMetadata(
        rule_id="validity.only_email",
        title="Email only",
        category=RuleScope.CELL,
        dimension=Dimension.VALIDITY,
        default_severity=Severity.INFO,
        description="targets a single column",
    )

    def __init__(self) -> None:
        self.seen: list[str] = []

    def targets_column(self, column: str, ctx: RuleContext) -> bool:
        return column == "email"

    def evaluate(self, unit: WorkUnit, ctx: RuleContext) -> Iterator[Issue]:
        if isinstance(unit, CellUnit):
            self.seen.append(unit.column)
        return iter(())


def test_cells_of_untargeted_columns_are_never_evaluated() -> None:
    """Column pruning is what keeps a wide file affordable.

    Without it a rule that only reads one column still pays for every cell of every other
    column — on a 44-column file that is 43/44 of the work wasted.
    """
    dataset = FakeDataset(["email", "city", "notes"], [["a@b.com", "Boston", "x"]] * 5)
    rule = _EmailOnlyRule()

    RuleEngine().run(dataset, (rule,), NeverCancel())

    assert set(rule.seen) == {"email"}
    assert len(rule.seen) == 5  # five rows of one column, not fifteen cells


def test_column_units_are_pruned_too() -> None:
    seen: list[str] = []

    class _OneColumn(BaseRule):
        metadata = RuleMetadata(
            rule_id="consistency.one_column",
            title="One column",
            category=RuleScope.COLUMN,
            dimension=Dimension.CONSISTENCY,
            default_severity=Severity.INFO,
            description="targets a single column",
        )

        def targets_column(self, column: str, ctx: RuleContext) -> bool:
            return column == "city"

        def evaluate(self, unit: WorkUnit, ctx: RuleContext) -> Iterator[Issue]:
            if isinstance(unit, ColumnUnit):
                seen.append(unit.column)
            return iter(())

    RuleEngine().run(FakeDataset(["email", "city"], [["a", "b"]]), (_OneColumn(),), NeverCancel())

    assert seen == ["city"]
