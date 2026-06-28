"""Tests for the rule/fixer base types and the registration collector."""

from __future__ import annotations

import importlib

from importdoctor.domain.rules.base import (
    FixKind,
    RuleScope,
    iter_builtin_fixers,
    iter_builtin_rules,
)


def test_builtins_self_register_on_import() -> None:
    importlib.import_module("importdoctor.infrastructure.rules")
    importlib.import_module("importdoctor.infrastructure.fixers")
    assert "whitespace.trim" in {r.rule_id for r in iter_builtin_rules()}
    assert "whitespace.trim" in {f.rule_id for f in iter_builtin_fixers()}


def test_rule_scope_values() -> None:
    assert {s.value for s in RuleScope} == {"cell", "column", "row", "cross_row", "dataset"}


def test_fix_kind_values() -> None:
    assert FixKind.NORMALIZE.value == "normalize"
    assert FixKind.REFORMAT.value == "reformat"


def test_base_rule_applies_to_defaults_true() -> None:
    from collections.abc import Iterator

    from importdoctor.domain.models.health import Dimension
    from importdoctor.domain.models.issue import Issue, Severity
    from importdoctor.domain.rules.base import (
        BaseRule,
        RuleContext,
        RuleMetadata,
        RuleScope,
        WorkUnit,
    )
    from tests.fakes.fake_dataset import FakeDataset

    class _NoopRule(BaseRule):
        metadata = RuleMetadata(
            rule_id="test.noop",
            title="Noop",
            category=RuleScope.CELL,
            dimension=Dimension.VALIDITY,
            default_severity=Severity.INFO,
            description="does nothing",
        )

        def evaluate(self, unit: WorkUnit, ctx: RuleContext) -> Iterator[Issue]:
            return iter(())

    rule = _NoopRule()
    assert rule.rule_id == "test.noop"
    assert rule.applies_to(RuleContext(dataset=FakeDataset(["a"], [["x"]]))) is True


def test_base_fixer_defaults() -> None:
    from importdoctor.domain.models.issue import Issue, Location, LocationScope, Severity
    from importdoctor.domain.rules.base import BaseFixer, Fix, FixKind
    from tests.fakes.fake_dataset import FakeDataset

    class _ConstFixer(BaseFixer):
        rule_id = "test.const"
        kind = FixKind.NORMALIZE

        def propose(self, issue: Issue, dataset: object) -> Fix | None:
            ref = issue.location.as_cell_ref()
            if ref is None:
                return None
            return Fix("test.const", ref, "a", "b", "label")

    fixer = _ConstFixer()
    ds = FakeDataset(["n"], [["a"], ["a"]])
    cell = Issue("test.const", Severity.INFO, "m", Location(LocationScope.CELL, 0, "n"))
    dataset_scope = Issue("test.const", Severity.INFO, "m", Location(LocationScope.DATASET))
    assert fixer.can_fix(cell, ds) is True  # default
    # propose_bulk maps propose and skips None results
    fixes = list(fixer.propose_bulk([cell, dataset_scope], ds))
    assert len(fixes) == 1
    assert fixes[0].new_value == "b"
