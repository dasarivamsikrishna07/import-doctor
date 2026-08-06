"""The deterministic rule-execution engine.

Iterates a :class:`Dataset` in chunks, feeds work units to the planned streaming rules, and
collects :class:`Issue`s (streamed to an optional ``on_batch`` callback) plus per-rule
:class:`RuleResult` summaries. Pure application logic — Qt-free, depends only on domain.

See ``docs/03-engine/01-rule-engine.md`` §6, §10, §11.

All five scopes execute. CELL, ROW, and COLUMN rules are evaluated per chunk as it streams
by; CROSS_ROW and DATASET rules fold each chunk into their own state and report once the
last chunk has passed, so the run remains a single pass over the dataset.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field

from importdoctor.application.engine.execution_plan import ExecutionPlan, build_plan
from importdoctor.constants import DATASET_CHUNK_ROWS
from importdoctor.domain.errors import OperationCancelled
from importdoctor.domain.models.dataset import Dataset, DatasetChunk
from importdoctor.domain.models.issue import Issue, Severity
from importdoctor.domain.models.rule_result import RuleResult
from importdoctor.domain.ports import CancellationToken
from importdoctor.domain.rules.base import (
    AnyRule,
    CellUnit,
    ColumnUnit,
    RowUnit,
    Rule,
    RuleContext,
    RuleScope,
    WorkUnit,
)

BatchCallback = Callable[[Sequence[Issue]], None]
ParamsByRule = Mapping[str, Mapping[str, object]]

_DEFAULT_BATCH_SIZE = 200


@dataclass(frozen=True, slots=True)
class ValidationReport:
    """The product of a validation run: all issues plus per-rule summaries."""

    issues: tuple[Issue, ...]
    rule_results: tuple[RuleResult, ...]


@dataclass(slots=True)
class _Accumulator:
    warnings: int = 0
    failures: int = 0
    infos: int = 0
    affected_rows: set[int] = field(default_factory=set)


class RuleEngine:
    """Plans and runs rules over a dataset deterministically."""

    def plan(self, rules: tuple[AnyRule, ...]) -> ExecutionPlan:
        return build_plan(rules)

    def run(
        self,
        dataset: Dataset,
        rules: tuple[AnyRule, ...],
        cancel: CancellationToken,
        params_by_rule: ParamsByRule | None = None,
        on_batch: BatchCallback | None = None,
        chunk_rows: int = DATASET_CHUNK_ROWS,
        batch_size: int = _DEFAULT_BATCH_SIZE,
    ) -> ValidationReport:
        params_by_rule = params_by_rule or {}
        execution = build_plan(rules)
        total_rows = dataset.n_rows()
        every_rule: tuple[AnyRule, ...] = (*execution.streaming, *execution.finalize)
        accumulators = {rule.rule_id: _Accumulator() for rule in every_rule}
        dimensions = {rule.rule_id: rule.metadata.dimension for rule in every_rule}
        contexts = {
            rule.rule_id: RuleContext(dataset=dataset, params=params_by_rule.get(rule.rule_id, {}))
            for rule in every_rule
        }
        # Finalize rules fold each chunk into their own state as it goes by, so the run stays a
        # single pass over the dataset no matter how many of them are enabled.
        active_finalize = tuple(
            rule for rule in execution.finalize if rule.applies_to(contexts[rule.rule_id])
        )
        states = {rule.rule_id: rule.new_state() for rule in active_finalize}

        collected: list[Issue] = []
        buffer: list[Issue] = []

        def flush() -> None:
            if not buffer:
                return
            collected.extend(buffer)
            if on_batch is not None:
                on_batch(tuple(buffer))
            buffer.clear()

        for chunk in dataset.chunks(chunk_rows):
            if cancel.is_cancelled():
                raise OperationCancelled("Validation was cancelled.")
            for rule in execution.streaming:
                ctx = contexts[rule.rule_id]
                if not rule.applies_to(ctx):
                    continue
                acc = accumulators[rule.rule_id]
                for unit in _iter_units(rule, chunk, ctx):
                    for issue in rule.evaluate(unit, ctx):
                        _record(acc, issue)
                        buffer.append(issue)
                        if len(buffer) >= batch_size:
                            flush()
            for finalize_rule in active_finalize:
                finalize_rule.observe(
                    chunk, states[finalize_rule.rule_id], contexts[finalize_rule.rule_id]
                )

        for finalize_rule in active_finalize:
            if cancel.is_cancelled():
                raise OperationCancelled("Validation was cancelled.")
            acc = accumulators[finalize_rule.rule_id]
            ctx = contexts[finalize_rule.rule_id]
            for issue in finalize_rule.finalize(states[finalize_rule.rule_id], ctx):
                _record(acc, issue)
                buffer.append(issue)
                if len(buffer) >= batch_size:
                    flush()
        flush()

        rule_results = tuple(
            RuleResult(
                rule_id=rule_id,
                dimension=dimensions[rule_id],
                passed=max(0, total_rows - len(acc.affected_rows)),
                warnings=acc.warnings,
                failures=acc.failures,
                infos=acc.infos,
                affected_rows=len(acc.affected_rows),
                evaluated_rows=total_rows,
                rule_weight=1.0,
            )
            for rule_id, acc in sorted(accumulators.items())
        )
        return ValidationReport(issues=tuple(collected), rule_results=rule_results)


def _record(acc: _Accumulator, issue: Issue) -> None:
    if issue.severity is Severity.ERROR:
        acc.failures += 1
    elif issue.severity is Severity.WARNING:
        acc.warnings += 1
    else:
        acc.infos += 1  # counted for reporting; does not change the rule's Outcome
    if issue.location.row is not None:
        acc.affected_rows.add(issue.location.row)


def _iter_units(rule: Rule, chunk: DatasetChunk, ctx: RuleContext) -> Iterator[WorkUnit]:
    category = rule.metadata.category
    if category is RuleScope.CELL:
        # Ask once per column, not once per cell: an email rule on a 44-column file would
        # otherwise re-derive "this is not an email column" forty-three million times.
        for column, values in chunk.data.items():
            if not rule.targets_column(column, ctx):
                continue
            for offset, value in enumerate(values):
                yield CellUnit(chunk.start_row + offset, column, value)
    elif category is RuleScope.ROW:
        for offset in range(chunk.n_rows):
            row_values = {column: chunk.data[column][offset] for column in chunk.data}
            yield RowUnit(chunk.start_row + offset, row_values)
    elif category is RuleScope.COLUMN:
        for column, values in chunk.data.items():
            if not rule.targets_column(column, ctx):
                continue
            yield ColumnUnit(column, values, chunk.start_row)
    # CROSS_ROW / DATASET rules do not take work units: they fold whole chunks into their own
    # state via observe() and report once at finalize time.
