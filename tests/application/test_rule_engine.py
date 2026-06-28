"""Tests for the execution planner and rule engine run loop."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from importdoctor.application.engine.execution_plan import build_plan
from importdoctor.application.engine.rule_engine import RuleEngine
from importdoctor.domain.errors import OperationCancelled
from importdoctor.domain.models.health import Dimension
from importdoctor.domain.models.issue import Issue, Location, LocationScope, Severity
from importdoctor.domain.rules.base import (
    BaseRule,
    RowUnit,
    RuleContext,
    RuleMetadata,
    RuleScope,
    WorkUnit,
)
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
    from importdoctor.infrastructure.rules.required_field import RequiredFieldRule

    ds = FakeDataset(["email"], [[""], ["a@b.com"]])
    report = RuleEngine().run(
        ds,
        (RequiredFieldRule(),),
        NeverCancel(),
        params_by_rule={"completeness.required-field": {"required_columns": ("email",)}},
    )
    assert len(report.issues) == 1
    assert report.issues[0].severity is Severity.ERROR
