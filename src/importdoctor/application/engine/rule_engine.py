"""The deterministic rule-execution engine.

Iterates a :class:`Dataset` in chunks, feeds work units to the planned streaming rules, and
collects :class:`Issue`s (streamed to an optional ``on_batch`` callback) plus per-rule
:class:`RuleResult` summaries. Pure application logic — Qt-free, depends only on domain.

See ``docs/03-engine/01-rule-engine.md`` §6, §10, §11.

NOTE (deferred): COLUMN aggregate and finalize-phase (CROSS_ROW/DATASET) execution are not
yet implemented — no built-in rules use them. ``build_plan`` already buckets them; the run
loop currently executes CELL- and ROW-scoped rules. Adding finalize execution does not change
this module's public surface.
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
from importdoctor.domain.rules.base import CellUnit, RowUnit, Rule, RuleContext, RuleScope, WorkUnit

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
    affected_rows: set[int] = field(default_factory=set)


class RuleEngine:
    """Plans and runs rules over a dataset deterministically."""

    def plan(self, rules: tuple[Rule, ...]) -> ExecutionPlan:
        return build_plan(rules)

    def run(
        self,
        dataset: Dataset,
        rules: tuple[Rule, ...],
        cancel: CancellationToken,
        params_by_rule: ParamsByRule | None = None,
        on_batch: BatchCallback | None = None,
        chunk_rows: int = DATASET_CHUNK_ROWS,
        batch_size: int = _DEFAULT_BATCH_SIZE,
    ) -> ValidationReport:
        params_by_rule = params_by_rule or {}
        execution = build_plan(rules)
        total_rows = dataset.n_rows()
        accumulators = {rule.rule_id: _Accumulator() for rule in execution.streaming}
        dimensions = {rule.rule_id: rule.metadata.dimension for rule in execution.streaming}
        contexts = {
            rule.rule_id: RuleContext(dataset=dataset, params=params_by_rule.get(rule.rule_id, {}))
            for rule in execution.streaming
        }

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
                for unit in _iter_units(rule, chunk):
                    for issue in rule.evaluate(unit, ctx):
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
    if issue.location.row is not None:
        acc.affected_rows.add(issue.location.row)


def _iter_units(rule: Rule, chunk: DatasetChunk) -> Iterator[WorkUnit]:
    category = rule.metadata.category
    if category is RuleScope.CELL:
        for column, values in chunk.data.items():
            for offset, value in enumerate(values):
                yield CellUnit(chunk.start_row + offset, column, value)
    elif category is RuleScope.ROW:
        for offset in range(chunk.n_rows):
            row_values = {column: chunk.data[column][offset] for column in chunk.data}
            yield RowUnit(chunk.start_row + offset, row_values)
    # COLUMN / CROSS_ROW / DATASET execution is deferred (see module docstring).
