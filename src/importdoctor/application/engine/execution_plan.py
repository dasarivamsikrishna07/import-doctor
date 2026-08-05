"""The execution plan: rules partitioned into streaming vs. finalize phases.

See ``docs/03-engine/01-rule-engine.md`` §6. Streaming rules (CELL/ROW/COLUMN) run as each
chunk arrives; finalize rules (CROSS_ROW/DATASET) accumulate and emit after the last chunk.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import cast

from importdoctor.domain.rules.base import AccumulatingRule, Rule, RuleScope

#: Either kind of rule; the registry holds both and the planner sorts them out.
type AnyRule = Rule | AccumulatingRule

_STREAMING_SCOPES = frozenset({RuleScope.CELL, RuleScope.ROW, RuleScope.COLUMN})


@dataclass(frozen=True, slots=True)
class ExecutionPlan:
    """An ordered plan: streaming rules run per-chunk; finalize rules run at the end."""

    streaming: tuple[Rule, ...]
    finalize: tuple[AccumulatingRule, ...]


def build_plan(rules: tuple[AnyRule, ...]) -> ExecutionPlan:
    """Partition ``rules`` (sorted by ``rule_id`` for determinism) into the two phases.

    Scope decides the phase, so a rule declaring CROSS_ROW or DATASET must implement the
    accumulating protocol — the cast records that contract rather than re-checking it per chunk.
    """
    ordered = sorted(rules, key=lambda r: r.rule_id)
    streaming = tuple(cast(Rule, r) for r in ordered if r.metadata.category in _STREAMING_SCOPES)
    finalize = tuple(
        cast(AccumulatingRule, r) for r in ordered if r.metadata.category not in _STREAMING_SCOPES
    )
    return ExecutionPlan(streaming=streaming, finalize=finalize)
