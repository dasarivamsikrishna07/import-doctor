"""In-memory :class:`RuleRegistry` and the default-registry builder.

The single lookup surface for rules, fixers, parsers, exporters, and schemas. Built-ins
self-register at import time (see :mod:`importdoctor.domain.rules.base`); the composition
root calls :func:`build_default_registry`. Iteration order is sorted by ``rule_id`` to
support deterministic execution (see ``docs/03-engine/01-rule-engine.md`` §11).
"""

from __future__ import annotations

import importlib
from collections.abc import Sequence

from importdoctor.domain.errors import PluginError
from importdoctor.domain.models.health import Dimension
from importdoctor.domain.models.schema import Schema
from importdoctor.domain.ports import Exporter, Parser
from importdoctor.domain.rules.base import (
    AnyRule,
    Fixer,
    RuleMetadata,
    RuleScope,
    iter_builtin_fixers,
    iter_builtin_rules,
)


class InMemoryRuleRegistry:
    """A process-local registry implementing the ``RuleRegistry`` port."""

    def __init__(self) -> None:
        self._rules: dict[str, AnyRule] = {}
        self._fixers: dict[str, Fixer] = {}
        self._parsers: dict[str, Parser] = {}
        self._exporters: dict[str, Exporter] = {}
        self._schemas: dict[str, Schema] = {}

    # --- registration ---
    def register_rule(self, rule: AnyRule) -> None:
        if rule.rule_id in self._rules:
            raise PluginError(f"A rule with id {rule.rule_id!r} is already registered.")
        self._rules[rule.rule_id] = rule

    def register_fixer(self, fixer: Fixer) -> None:
        if fixer.rule_id in self._fixers:
            raise PluginError(f"A fixer for rule {fixer.rule_id!r} is already registered.")
        self._fixers[fixer.rule_id] = fixer

    def register_parser(self, parser: Parser) -> None:
        self._parsers[parser.format_id] = parser

    def register_exporter(self, exporter: Exporter) -> None:
        self._exporters[exporter.format_id] = exporter

    def register_schema(self, schema: Schema) -> None:
        self._schemas[schema.name] = schema

    # --- rule lookup ---
    def get(self, rule_id: str) -> AnyRule:
        try:
            return self._rules[rule_id]
        except KeyError:
            raise PluginError(f"No rule registered with id {rule_id!r}.") from None

    def rule(self, rule_id: str) -> AnyRule | None:
        return self._rules.get(rule_id)

    def fixer_for(self, rule_id: str) -> Fixer | None:
        return self._fixers.get(rule_id)

    def metadata(self, rule_id: str) -> RuleMetadata:
        return self.get(rule_id).metadata

    def all_rules(self) -> Sequence[AnyRule]:
        return [self._rules[rid] for rid in sorted(self._rules)]

    def by_category(self, category: RuleScope) -> Sequence[AnyRule]:
        return [r for r in self.all_rules() if r.metadata.category is category]

    def by_dimension(self, dimension: Dimension) -> Sequence[AnyRule]:
        return [r for r in self.all_rules() if r.metadata.dimension is dimension]

    # --- parser/exporter lookup ---
    def parser_for(self, format_id: str) -> Parser | None:
        return self._parsers.get(format_id)

    def exporter_for(self, format_id: str) -> Exporter | None:
        return self._exporters.get(format_id)

    def all_parsers(self) -> dict[str, Parser]:
        return dict(self._parsers)

    def all_exporters(self) -> dict[str, Exporter]:
        return dict(self._exporters)


def build_default_registry() -> InMemoryRuleRegistry:
    """Build a registry populated with all built-in rules and fixers.

    Importing the built-in packages triggers their ``@register`` decorators; the collected
    rules/fixers are then registered into a fresh registry.
    """
    importlib.import_module("importdoctor.infrastructure.rules")
    importlib.import_module("importdoctor.infrastructure.fixers")
    registry = InMemoryRuleRegistry()
    for rule in iter_builtin_rules():
        if registry.rule(rule.rule_id) is None:
            registry.register_rule(rule)
    for fixer in iter_builtin_fixers():
        if registry.fixer_for(fixer.rule_id) is None:
            registry.register_fixer(fixer)
    for parser in _builtin_parsers():
        registry.register_parser(parser)
    for exporter in _builtin_exporters():
        registry.register_exporter(exporter)
    return registry


def _builtin_parsers() -> tuple[Parser, ...]:
    """Instantiate the built-in format parsers (imported lazily to keep this module light)."""
    from importdoctor.infrastructure.parsers import (
        CsvParser,
        JsonParser,
        XlsParser,
        XlsxParser,
        XmlParser,
    )

    return (CsvParser(), XlsxParser(), XlsParser(), JsonParser(), XmlParser())


def _builtin_exporters() -> tuple[Exporter, ...]:
    """Instantiate the built-in format exporters (imported lazily)."""
    from importdoctor.infrastructure.exporters import (
        CsvExporter,
        JsonExporter,
        XlsxExporter,
        XmlExporter,
    )

    return (CsvExporter(), XlsxExporter(), JsonExporter(), XmlExporter())
