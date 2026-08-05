"""The execution plan: rules partitioned into streaming vs. finalize phases.

See ``docs/03-engine/01-rule-engine.md`` §6. Streaming rules (CELL/ROW/COLUMN) run as each
chunk arrives; finalize rules (CROSS_ROW/DATASET) accumulate and emit after the last chunk.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import cast

from importdoctor.domain.rules.base import AccumulatingRule, AnyRule, Rule, RuleScope

_STREAMING_SCOPES = frozenset({RuleScope.CELL, RuleScope.ROW, RuleScope.COLUMN})


@dataclass(frozen=True, slots=True)
class ExecutionPlan:
    """An ordered plan: streaming rules run per-chunk; finalize rules run at the end."""

    streaming: tuple[Rule, ...]
    finalize: tuple[AccumulatingRule, ...]


def build_plan(rules: tuple[AnyRule, ...]) -> ExecutionPlan:
    """Partition ``rules`` (sorted by ``rule_id`` for determinism) into the two phases.

    Capability decides the phase, not scope alone. CROSS_ROW and DATASET are always
    accumulating, but COLUMN goes both ways: a rule that can judge a column from one chunk
    streams, while one needing the whole column first — "is this column's date order
    ambiguous?" cannot be answered from ten rows — must finalize. Spec §6 calls these
    full-pass COLUMN rules. Routing them by which protocol they implement means a rule cannot
    be planned into a phase whose methods it does not have.
    """
    ordered = sorted(rules, key=lambda r: r.rule_id)
    streaming: list[Rule] = []
    finalize: list[AccumulatingRule] = []
    for rule in ordered:
        if isinstance(rule, AccumulatingRule) or rule.metadata.category not in _STREAMING_SCOPES:
            finalize.append(cast(AccumulatingRule, rule))
        else:
            streaming.append(rule)
    return ExecutionPlan(streaming=tuple(streaming), finalize=tuple(finalize))
