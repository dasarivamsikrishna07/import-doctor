"""Tests for the in-memory rule registry and default-registry builder."""

from __future__ import annotations

import pytest

from importdoctor.domain.errors import PluginError
from importdoctor.domain.models.health import Dimension
from importdoctor.domain.ports import RuleRegistry
from importdoctor.domain.rules.base import RuleScope
from importdoctor.infrastructure.registry import (
    InMemoryRuleRegistry,
    build_default_registry,
)

_BUILTIN_RULE_IDS = {
    "whitespace.trim",
    "completeness.required_missing",
    "encoding.non_printable",
}


def test_registry_satisfies_port() -> None:
    assert isinstance(InMemoryRuleRegistry(), RuleRegistry)


def test_default_registry_has_builtins() -> None:
    reg = build_default_registry()
    assert _BUILTIN_RULE_IDS <= {r.rule_id for r in reg.all_rules()}


def test_get_and_rule_lookup() -> None:
    reg = build_default_registry()
    assert reg.get("whitespace.trim").rule_id == "whitespace.trim"
    assert reg.rule("does.not.exist") is None


def test_get_missing_raises() -> None:
    with pytest.raises(PluginError):
        InMemoryRuleRegistry().get("missing")


def test_duplicate_rule_raises() -> None:
    reg = build_default_registry()
    with pytest.raises(PluginError, match="already registered"):
        reg.register_rule(reg.get("whitespace.trim"))


def test_all_rules_sorted_by_id() -> None:
    ids = [r.rule_id for r in build_default_registry().all_rules()]
    assert ids == sorted(ids)


def test_fixer_pairing_and_metadata() -> None:
    reg = build_default_registry()
    assert reg.fixer_for("whitespace.trim") is not None
    assert reg.fixer_for("completeness.required_missing") is None
    assert reg.metadata("completeness.required_missing").has_fixer is False
    assert reg.metadata("whitespace.trim").has_fixer is True


def test_by_category() -> None:
    rules = build_default_registry().by_category(RuleScope.CELL)
    assert rules
    assert all(r.metadata.category is RuleScope.CELL for r in rules)


def test_by_dimension() -> None:
    rules = build_default_registry().by_dimension(Dimension.COMPLETENESS)
    assert any(r.rule_id == "completeness.required_missing" for r in rules)


def test_duplicate_fixer_raises() -> None:
    reg = build_default_registry()
    fixer = reg.fixer_for("whitespace.trim")
    assert fixer is not None
    with pytest.raises(PluginError, match="already registered"):
        reg.register_fixer(fixer)


class _FakeParser:
    format_id = "csv"


class _FakeExporter:
    format_id = "csv"


def test_parser_and_exporter_registration_and_lookup() -> None:
    reg = InMemoryRuleRegistry()
    parser, exporter = _FakeParser(), _FakeExporter()
    reg.register_parser(parser)  # type: ignore[arg-type]
    reg.register_exporter(exporter)  # type: ignore[arg-type]
    assert reg.parser_for("csv") is parser
    assert reg.exporter_for("csv") is exporter
    assert reg.parser_for("missing") is None
    assert reg.exporter_for("missing") is None
    assert reg.all_parsers() == {"csv": parser}
    assert reg.all_exporters() == {"csv": exporter}


def test_schema_registration() -> None:
    from importdoctor.domain.models.schema import ColumnSchema, Schema

    reg = InMemoryRuleRegistry()
    reg.register_schema(
        Schema(schema_id="people", name="people", version=1, columns=(ColumnSchema(name="email"),))
    )
