"""Markdown renderer for the :class:`Report` model.

Turns the format-agnostic :class:`Report` into a Markdown document. Reuses
:func:`doc_generator.system_info_markdown` (unmodified) for the System Information block and formats
the remaining sections as deterministic tables/lists from the model. A future PDF/HTML renderer
implements the same :class:`ReportRenderer` port against the same model — no business-logic change.

Determinism: the only time input is ``report.generated_at`` (epoch seconds), formatted as a fixed
UTC ISO-8601 string with a numeric ``strftime`` pattern (locale-independent). No clock/RNG here.
"""

from __future__ import annotations

from datetime import UTC, datetime

from importdoctor.application.reporting.doc_generator import system_info_markdown
from importdoctor.domain.models.report import (
    DatasetInfo,
    ExportInfo,
    HealthSummary,
    ImportInfo,
    Report,
    RuleReferenceRow,
    RuleSummaryRow,
    SeverityCount,
)


def _iso_utc(epoch_seconds: float) -> str:
    """Format an epoch timestamp as ``YYYY-MM-DDTHH:MM:SSZ`` (UTC, locale-independent)."""
    return datetime.fromtimestamp(epoch_seconds, tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _escape(text: str) -> str:
    """Escape the Markdown table-cell separator."""
    return text.replace("|", "\\|")


class MarkdownReportRenderer:
    """Renders a :class:`Report` to Markdown. Implements the ``ReportRenderer`` port."""

    format_id = "markdown"
    extension = ".md"

    def render(self, report: Report) -> str:
        sections = [
            f"# {report.title}",
            "",
            self._overview(report),
            self._dataset(report.dataset),
            self._statistics(report.dataset),
            self._health(report.health),
            self._severity(report.severity_counts, report.total_issues),
            self._rule_summary(report.rule_summary),
            self._import(report.import_info),
            self._export(report.export_info),
            self._rule_reference(report.rule_reference),
        ]
        return "\n".join(section for section in sections if section) + "\n"

    # --- sections ----------------------------------------------------------------------------

    def _overview(self, report: Report) -> str:
        # Reuse the shared key-value renderer for the System Information block.
        info = {
            "Application": f"{report.app_name} {report.app_version}",
            "Generated": _iso_utc(report.generated_at),
            "Dataset": report.dataset.name,
            "Rows": f"{report.dataset.row_count:,}",
            "Columns": f"{report.dataset.column_count:,}",
            "Total issues": f"{report.total_issues:,}",
        }
        return system_info_markdown(info).replace("# System Information", "## System Information")

    def _dataset(self, dataset: DatasetInfo) -> str:
        return (
            f"## Dataset Information\n\n"
            f"- **Name:** {_escape(dataset.name)}\n"
            f"- **Rows:** {dataset.row_count:,}\n"
            f"- **Columns:** {dataset.column_count:,}\n"
        )

    def _statistics(self, dataset: DatasetInfo) -> str:
        lines = [
            "## Statistics",
            "",
            "| Column | Type | Non-empty | Empty | Fill rate |",
            "|---|---|---|---|---|",
        ]
        for col in dataset.columns:
            total = col.non_empty + col.empty
            fill = f"{(col.non_empty / total * 100):.1f}%" if total else "n/a"
            lines.append(
                f"| {_escape(col.name)} | {col.inferred_type} "
                f"| {col.non_empty:,} | {col.empty:,} | {fill} |"
            )
        return "\n".join(lines) + "\n"

    def _health(self, health: HealthSummary | None) -> str:
        if health is None:
            return ""
        overall = f"{health.overall:.0f}" if health.overall is not None else "N/A"
        lines = [
            "## Health Score",
            "",
            f"**Overall:** {overall} ({health.band})",
            "",
            f"- **Rows evaluated:** {health.total_rows:,}",
            # The issue total is stated by System Information and Severity Counts already.
            # Printing it a third time from a third source is how one report came to claim both
            # 18 and 10 issues for the same dataset.
        ]
        if health.dimensions:
            lines += ["", "| Dimension | Score |", "|---|---|"]
            for dim in health.dimensions:
                value = f"{dim.value:.0f}" if dim.value is not None else "N/A"
                lines.append(f"| {dim.dimension} | {value} |")
        return "\n".join(lines) + "\n"

    def _severity(self, counts: tuple[SeverityCount, ...], total: int) -> str:
        lines = ["## Severity Counts", "", f"**Total issues:** {total:,}", ""]
        for count in counts:
            lines.append(f"- {count.severity.title()}: {count.count:,}")
        return "\n".join(lines) + "\n"

    def _rule_summary(self, rules: tuple[RuleSummaryRow, ...]) -> str:
        lines = [
            "## Validation Summary",
            "",
            "| Rule | Dimension | Issues | Affected rows | Evaluated rows |",
            "|---|---|---|---|---|",
        ]
        if not rules:
            lines.append("| _(no rules evaluated)_ | | | | |")
        for rule in rules:
            lines.append(
                f"| `{rule.rule_id}` | {rule.dimension} | {rule.issue_count:,} "
                f"| {rule.affected_rows:,} | {rule.evaluated_rows:,} |"
            )
        return "\n".join(lines) + "\n"

    def _import(self, info: ImportInfo | None) -> str:
        if info is None:
            return ""
        delimiter = repr(info.delimiter) if info.delimiter is not None else "n/a"
        return (
            "## Import Information\n\n"
            f"- **Format:** {info.format_id}\n"
            f"- **Encoding:** {info.encoding}\n"
            f"- **Delimiter:** {delimiter}\n"
            f"- **Rows read:** {info.rows_emitted:,}\n"
            f"- **Rows skipped:** {info.rows_skipped:,}\n"
            f"- **Truncated:** {'yes' if info.truncated else 'no'}\n"
        )

    def _export(self, info: ExportInfo | None) -> str:
        if info is None:
            return "## Export Information\n\n_No export has been performed yet._\n"
        return (
            "## Export Information\n\n"
            f"- **Path:** {_escape(info.path)}\n"
            f"- **Format:** {info.format_id}\n"
            f"- **Rows written:** {info.rows_written:,}\n"
            f"- **Columns written:** {info.columns_written:,}\n"
            f"- **Cells sanitized (formula-safety):** {info.sanitized_cells:,}\n"
        )

    def _rule_reference(self, rules: tuple[RuleReferenceRow, ...]) -> str:
        if not rules:
            return ""
        lines = [
            "## Rule Reference",
            "",
            "| Rule | Category | Dimension | Severity | Description |",
            "|---|---|---|---|---|",
        ]
        for rule in rules:
            lines.append(
                f"| `{rule.rule_id}` | {rule.category} | {rule.dimension} "
                f"| {rule.severity} | {_escape(rule.description)} |"
            )
        return "\n".join(lines) + "\n"
