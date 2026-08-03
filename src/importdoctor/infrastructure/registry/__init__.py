"""Concrete rule/fixer/parser/exporter registry and the plugin loader."""

from __future__ import annotations

from importdoctor.infrastructure.registry.plugin_loader import (
    PluginCandidate,
    PluginLoader,
    PluginRecord,
    PluginStatus,
    discover_installed,
)
from importdoctor.infrastructure.registry.rule_registry import (
    InMemoryRuleRegistry,
    build_default_registry,
)

__all__ = [
    "InMemoryRuleRegistry",
    "PluginCandidate",
    "PluginLoader",
    "PluginRecord",
    "PluginStatus",
    "build_default_registry",
    "discover_installed",
]
