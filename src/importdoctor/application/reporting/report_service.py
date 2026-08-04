"""Report use case: assemble a :class:`Report` from the current staged run, render, and write.

``ReportService`` is the single place report *content* is decided. It reads the **current staged
dataset** plus the latest validation/health results and import/export provenance, builds a
format-agnostic :class:`Report`, renders it via an injected :class:`ReportRenderer`, and persists it
via an injected :class:`ReportWriter`. It is deterministic (``generated_at`` is an input, not read
from the clock — mirroring :class:`HealthService`), performs no I/O of its own beyond the writer,
and never mutates application state. See ``docs/07-quality/06-documentation-generator.md``.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from importdoctor.application.engine.rule_engine import ValidationReport
from importdoctor.application.tasks.cancellation import NullCancellationToken
from importdoctor.constants import APP_NAME
from importdoctor.domain.errors import OperationCancelled, UnsupportedFormatError
from importdoctor.domain.models.dataset import Dataset
from importdoctor.domain.models.export import ExportResult
from importdoctor.domain.models.health import HealthScore
from importdoctor.domain.models.issue import Severity
from importdoctor.domain.models.parsing import ParseResult
from importdoctor.domain.models.report import (
    ColumnStat,
    DatasetInfo,
    DimensionScoreRow,
    ExportInfo,
    HealthSummary,
    ImportInfo,
    Report,
    RuleReferenceRow,
    RuleSummaryRow,
    SeverityCount,
)
from importdoctor.domain.ports import (
    CancellationToken,
    ProgressFn,
    ReportRenderer,
    ReportWriter,
)
from importdoctor.domain.rules.base import RuleMetadata

_REPORT_TITLE = "Data Quality Report"


@dataclass(frozen=True, slots=True)
class ReportContext:
    """Everything the report needs, captured from the current session (read-only)."""

    dataset: Dataset
    source_name: str
    app_version: str
    validation: ValidationReport | None = None
    health: HealthScore | None = None
    parse_result: ParseResult | None = None
    export_result: ExportResult | None = None
    export_format_id: str | None = None
    rule_metadata: tuple[RuleMetadata, ...] = ()


@dataclass(frozen=True, slots=True)
class RenderedReport:
    """A rendered report ready to persist."""

    format_id: str
    extension: str
    text: str


class ReportService:
    """Builds, renders, and writes data-quality reports."""

    def __init__(self, renderers: Sequence[ReportRenderer], writer: ReportWriter) -> None:
        self._renderers = {r.format_id: r for r in renderers}
        self._writer = writer

    def formats(self) -> tuple[str, ...]:
        """The registered report format ids, sorted."""
        return tuple(sorted(self._renderers))

    # --- building (pure) ---------------------------------------------------------------------

    def build_report(self, context: ReportContext, generated_at: float) -> Report:
        """Assemble a :class:`Report` from ``context`` (deterministic; reads only)."""
        return Report(
            title=_REPORT_TITLE,
            app_name=APP_NAME,
            app_version=context.app_version,
            generated_at=generated_at,
            dataset=_dataset_info(context.dataset, context.source_name),
            total_issues=_total_issues(context.validation),
            severity_counts=_severity_counts(context.validation),
            rule_summary=_rule_summary(context.validation),
            rule_reference=_rule_reference(context.rule_metadata),
            import_info=_import_info(context.parse_result),
            export_info=_export_info(context.export_result, context.export_format_id),
            health=_health_summary(context.health),
        )

    # --- rendering / writing -----------------------------------------------------------------

    def generate(
        self,
        context: ReportContext,
        format_id: str,
        generated_at: float,
        cancel: CancellationToken | None = None,
        on_progress: ProgressFn | None = None,
    ) -> RenderedReport:
        """Build and render the report to text (no file is written)."""
        renderer = self._renderers.get(format_id)
        if renderer is None:
            raise UnsupportedFormatError(f"No report renderer for format {format_id!r}.")
        token = cancel or NullCancellationToken()
        if on_progress is not None:
            on_progress(10)
        report = self.build_report(context, generated_at)
        if token.is_cancelled():
            raise OperationCancelled("Report generation was cancelled.")
        if on_progress is not None:
            on_progress(60)
        text = renderer.render(report)
        if on_progress is not None:
            on_progress(100)
        return RenderedReport(format_id=renderer.format_id, extension=renderer.extension, text=text)

    def export(
        self,
        path: str,
        context: ReportContext,
        format_id: str,
        generated_at: float,
        cancel: CancellationToken | None = None,
        on_progress: ProgressFn | None = None,
        overwrite: bool = True,
    ) -> str:
        """Generate and atomically write the report; returns the destination ``path``."""
        rendered = self.generate(context, format_id, generated_at, cancel, on_progress)
        self._writer.write(rendered.text, path, overwrite=overwrite)
        return path


# --- assembly helpers (module-level, pure) ---------------------------------------------------


def _is_present(value: object) -> bool:
    return value is not None and value != ""


def _dataset_info(dataset: Dataset, source_name: str) -> DatasetInfo:
    columns = dataset.columns
    stats: list[ColumnStat] = []
    for spec in columns:
        non_empty = sum(1 for value in dataset.iter_column(spec.name) if _is_present(value))
        stats.append(
            ColumnStat(
                name=spec.name,
                inferred_type=spec.inferred_type.value,
                non_empty=non_empty,
                empty=dataset.n_rows() - non_empty,
            )
        )
    return DatasetInfo(
        name=source_name or "(unsaved dataset)",
        row_count=dataset.n_rows(),
        column_count=len(columns),
        columns=tuple(stats),
    )


def _total_issues(validation: ValidationReport | None) -> int:
    return len(validation.issues) if validation is not None else 0


def _severity_counts(validation: ValidationReport | None) -> tuple[SeverityCount, ...]:
    counts = {severity: 0 for severity in Severity}
    if validation is not None:
        for issue in validation.issues:
            counts[issue.severity] += 1
    return tuple(SeverityCount(severity=sev.value, count=counts[sev]) for sev in Severity)


def _rule_summary(validation: ValidationReport | None) -> tuple[RuleSummaryRow, ...]:
    if validation is None:
        return ()
    rows = [
        RuleSummaryRow(
            rule_id=result.rule_id,
            dimension=result.dimension.value,
            issue_count=result.issue_count,
            affected_rows=result.affected_rows,
            evaluated_rows=result.evaluated_rows,
        )
        for result in validation.rule_results
    ]
    return tuple(sorted(rows, key=lambda r: r.rule_id))


def _rule_reference(metadata: Sequence[RuleMetadata]) -> tuple[RuleReferenceRow, ...]:
    rows = [
        RuleReferenceRow(
            rule_id=meta.rule_id,
            category=meta.category.value,
            dimension=meta.dimension.value,
            severity=meta.default_severity.value,
            description=meta.description,
        )
        for meta in metadata
    ]
    return tuple(sorted(rows, key=lambda r: r.rule_id))


def _import_info(parse_result: ParseResult | None) -> ImportInfo | None:
    if parse_result is None:
        return None
    options = parse_result.effective_options
    stats = parse_result.stats
    return ImportInfo(
        format_id=options.format_id or "",
        encoding=stats.encoding_used,
        delimiter=options.delimiter,
        rows_emitted=stats.rows_emitted,
        rows_skipped=stats.rows_skipped,
        truncated=stats.truncated,
    )


def _export_info(export_result: ExportResult | None, format_id: str | None) -> ExportInfo | None:
    if export_result is None:
        return None
    stats = export_result.stats
    return ExportInfo(
        path=export_result.path,
        format_id=format_id or "",
        rows_written=stats.rows_written,
        columns_written=stats.columns_written,
        sanitized_cells=stats.sanitized_cells,
    )


def _health_summary(health: HealthScore | None) -> HealthSummary | None:
    if health is None:
        return None
    dimensions = tuple(
        DimensionScoreRow(dimension=dim.dimension.value, value=dim.value)
        for dim in sorted(health.dimensions, key=lambda d: d.dimension.value)
    )
    return HealthSummary(
        overall=health.overall,
        band=health.grade(),
        total_rows=health.total_rows,
        total_issues=health.total_issues,
        dimensions=dimensions,
    )
