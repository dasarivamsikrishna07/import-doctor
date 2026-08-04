"""Validation use case: run the enabled rules over a dataset and report issues.

Qt-free; depends on a :class:`RuleRegistry` (for the rule set) and the :class:`RuleEngine`.
"""

from __future__ import annotations

from collections.abc import Collection

from importdoctor.application.engine.rule_engine import (
    BatchCallback,
    ParamsByRule,
    RuleEngine,
    ValidationReport,
)
from importdoctor.application.tasks.cancellation import NullCancellationToken
from importdoctor.domain.models.dataset import Dataset
from importdoctor.domain.ports import CancellationToken, RuleRegistry


class ValidationService:
    """Validates a dataset using the registry's rules and the rule engine."""

    def __init__(self, registry: RuleRegistry, engine: RuleEngine | None = None) -> None:
        self._registry = registry
        self._engine = engine or RuleEngine()

    def validate(
        self,
        dataset: Dataset,
        cancel: CancellationToken | None = None,
        params_by_rule: ParamsByRule | None = None,
        on_batch: BatchCallback | None = None,
        enabled_rule_ids: Collection[str] | None = None,
    ) -> ValidationReport:
        """Run the enabled registered rules over ``dataset`` and return the report.

        ``enabled_rule_ids`` (``None`` ⇒ all rules) restricts the run to the given rule ids, so a
        rule disabled in the Rule Manager does not execute.
        """
        rules = tuple(self._registry.all_rules())
        if enabled_rule_ids is not None:
            allowed = set(enabled_rule_ids)
            rules = tuple(rule for rule in rules if rule.rule_id in allowed)
        return self._engine.run(
            dataset,
            rules,
            cancel or NullCancellationToken(),
            params_by_rule=params_by_rule,
            on_batch=on_batch,
        )
