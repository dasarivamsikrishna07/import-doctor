"""Domain value objects, enums, and core protocols.

Re-exports the canonical domain types so callers can ``from importdoctor.domain.models
import Issue, Severity, ...``. Field-level definitions live in the per-concept modules and
are specified in ``docs/02-architecture/02-domain-model.md``.
"""

from __future__ import annotations

from importdoctor.domain.models.column import ColumnSpec, ColumnType
from importdoctor.domain.models.dataset import Dataset, DatasetChunk
from importdoctor.domain.models.duplicates import (
    DuplicateGroup,
    DuplicateMember,
    MatchKind,
    NormalizationOptions,
    RepresentativeStrategy,
)
from importdoctor.domain.models.export import (
    ChangeLogFormat,
    ExportOptions,
    ExportResult,
    ExportStats,
    FormulaSafety,
    JsonShape,
    Quoting,
    XmlFieldMapping,
    XmlTargetKind,
)
from importdoctor.domain.models.fix import CellEdit, Changeset, FixCommand, FixType
from importdoctor.domain.models.health import (
    Band,
    Dimension,
    DimensionScore,
    DimensionWeights,
    HealthScore,
    HealthSnapshot,
    Outcome,
    RuleScore,
)
from importdoctor.domain.models.issue import (
    CellRef,
    FixSuggestion,
    Issue,
    Location,
    LocationScope,
    Severity,
)
from importdoctor.domain.models.parsing import ParseResult, ParseStats, SniffResult
from importdoctor.domain.models.recovery import (
    RECOVERY_FORMAT_VERSION,
    JournalReadResult,
    JournalRecord,
)
from importdoctor.domain.models.rule_result import RuleResult
from importdoctor.domain.models.schema import (
    ColumnSchema,
    Constraints,
    HeaderMapping,
    InferenceOptions,
    Schema,
)
from importdoctor.domain.models.session import (
    SESSION_FORMAT_VERSION,
    BadRowPolicy,
    ParseOptions,
    Session,
    SourceRef,
    ViewState,
)

__all__ = [
    "RECOVERY_FORMAT_VERSION",
    "SESSION_FORMAT_VERSION",
    "BadRowPolicy",
    "Band",
    "CellEdit",
    "CellRef",
    "ChangeLogFormat",
    "Changeset",
    "ColumnSchema",
    "ColumnSpec",
    "ColumnType",
    "Constraints",
    "Dataset",
    "DatasetChunk",
    "Dimension",
    "DimensionScore",
    "DimensionWeights",
    "DuplicateGroup",
    "DuplicateMember",
    "ExportOptions",
    "ExportResult",
    "ExportStats",
    "FixCommand",
    "FixSuggestion",
    "FixType",
    "FormulaSafety",
    "HeaderMapping",
    "HealthScore",
    "HealthSnapshot",
    "InferenceOptions",
    "Issue",
    "JournalReadResult",
    "JournalRecord",
    "JsonShape",
    "Location",
    "LocationScope",
    "MatchKind",
    "NormalizationOptions",
    "Outcome",
    "ParseOptions",
    "ParseResult",
    "ParseStats",
    "Quoting",
    "RepresentativeStrategy",
    "RuleResult",
    "RuleScore",
    "Schema",
    "Session",
    "Severity",
    "SniffResult",
    "SourceRef",
    "ViewState",
    "XmlFieldMapping",
    "XmlTargetKind",
]
