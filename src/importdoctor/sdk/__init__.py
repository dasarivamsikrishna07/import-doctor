"""Import Doctor Plugin SDK — the stable, versioned public API for plugin authors.

Everything importable from ``importdoctor.sdk`` (and listed in ``__all__``) is **stable** and
governed by the SemVer policy in ``docs/04-plugins/02-plugin-sdk.md`` §3. Anything not reachable
here is internal and may change without notice. The SDK is a curated façade over the domain
ports and value types plus author base classes/helpers; it imports nothing heavy (no Qt, no
pandas/pyarrow) — consistent with the domain-purity rule.

Plugin authors depend only on this package, never on ``importdoctor.application`` or
``importdoctor.infrastructure``.
"""

from __future__ import annotations

# --- exceptions ---
from importdoctor.domain.errors import (
    ParseError,
    PluginError,
    UnsupportedFormatError,
    ValidationError,
)

# --- value types (data plugins read and produce) ---
from importdoctor.domain.models.dataset import Dataset, DatasetChunk
from importdoctor.domain.models.fix import CellEdit, Changeset, FixCommand, FixType
from importdoctor.domain.models.health import HealthScore
from importdoctor.domain.models.issue import CellRef, Issue, Location, Severity
from importdoctor.domain.models.rule_result import RuleResult
from importdoctor.domain.models.schema import ColumnSchema, Schema

# --- ports (Protocols authors implement) ---
from importdoctor.domain.ports import (
    CancellationToken,
    Exporter,
    Fixer,
    Parser,
    ProgressFn,
    Rule,
    SchemaValidator,
)

# --- rule authoring surface ---
from importdoctor.domain.rules.base import (
    Fix,
    RuleContext,
    RuleMetadata,
    RuleScope,
    register,
)

# --- SDK-provided base classes and helpers ---
from importdoctor.sdk.base import BaseExporter, BaseFixer, BaseParser, BaseRule
from importdoctor.sdk.manifest import (
    EntryPointRef,
    PluginManifest,
    load_manifest,
    parse_manifest,
)
from importdoctor.sdk.params import Param, param
from importdoctor.sdk.permissions import FilesystemAccess, Permissions
from importdoctor.sdk.version import API_VERSION, SDK_VERSION, Version, compatible

__all__ = [
    "API_VERSION",
    "SDK_VERSION",
    "BaseExporter",
    "BaseFixer",
    "BaseParser",
    "BaseRule",
    "CancellationToken",
    "CellEdit",
    "CellRef",
    "Changeset",
    "ColumnSchema",
    "Dataset",
    "DatasetChunk",
    "EntryPointRef",
    "Exporter",
    "FilesystemAccess",
    "Fix",
    "FixCommand",
    "FixType",
    "Fixer",
    "HealthScore",
    "Issue",
    "Location",
    "Param",
    "ParseError",
    "Parser",
    "Permissions",
    "PluginError",
    "PluginManifest",
    "ProgressFn",
    "Rule",
    "RuleContext",
    "RuleMetadata",
    "RuleResult",
    "RuleScope",
    "Schema",
    "SchemaValidator",
    "Severity",
    "UnsupportedFormatError",
    "ValidationError",
    "Version",
    "compatible",
    "load_manifest",
    "param",
    "parse_manifest",
    "register",
]
