"""The format-agnostic quality-report model.

A :class:`Report` is a structured, pure-data snapshot of a data-quality run — dataset info,
import/export provenance, health, severity counts, per-rule summary, and the installed-rule
reference. It carries **no formatting**: renderers (Markdown today; PDF/HTML later) turn it into a
concrete document, so new output formats reuse this model and the report-building business logic
unchanged (see ``docs/07-quality/06-documentation-generator.md`` and ADR-006's model-first pattern).

The report is a deterministic function of its inputs: ``generated_at`` is supplied by the caller
(not read from the clock here), so building the same report twice yields identical output.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ColumnStat:
    """Per-column fill statistics over the (current, staged) dataset."""

    name: str
    inferred_type: str
    non_empty: int
    empty: int


@dataclass(frozen=True, slots=True)
class DatasetInfo:
    """Structural summary of the dataset the report describes."""

    name: str
    row_count: int
    column_count: int
    columns: tuple[ColumnStat, ...]


@dataclass(frozen=True, slots=True)
class ImportInfo:
    """Provenance of how the data was imported."""

    format_id: str
    encoding: str
    delimiter: str | None
    rows_emitted: int
    rows_skipped: int
    truncated: bool


@dataclass(frozen=True, slots=True)
class ExportInfo:
    """Provenance of the most recent export (if any)."""

    path: str
    format_id: str
    rows_written: int
    columns_written: int
    sanitized_cells: int


@dataclass(frozen=True, slots=True)
class SeverityCount:
    """Issue count for one severity level."""

    severity: str
    count: int


@dataclass(frozen=True, slots=True)
class RuleSummaryRow:
    """One rule's contribution to the validation run."""

    rule_id: str
    dimension: str
    issue_count: int
    affected_rows: int
    evaluated_rows: int


@dataclass(frozen=True, slots=True)
class DimensionScoreRow:
    """A health dimension's rolled-up score (``value`` is ``None`` when not evaluated)."""

    dimension: str
    value: float | None


@dataclass(frozen=True, slots=True)
class HealthSummary:
    """The health score and its per-dimension breakdown."""

    overall: float | None
    band: str
    total_rows: int
    total_issues: int
    dimensions: tuple[DimensionScoreRow, ...]


@dataclass(frozen=True, slots=True)
class RuleReferenceRow:
    """One installed rule, for the rule-reference appendix."""

    rule_id: str
    category: str
    dimension: str
    severity: str
    description: str


@dataclass(frozen=True, slots=True)
class Report:
    """A complete, format-agnostic data-quality report (renderer input)."""

    title: str
    app_name: str
    app_version: str
    generated_at: float  # epoch seconds, supplied by the caller (kept for determinism)
    dataset: DatasetInfo
    total_issues: int
    severity_counts: tuple[SeverityCount, ...]
    rule_summary: tuple[RuleSummaryRow, ...]
    rule_reference: tuple[RuleReferenceRow, ...]
    import_info: ImportInfo | None = None
    export_info: ExportInfo | None = None
    health: HealthSummary | None = None
