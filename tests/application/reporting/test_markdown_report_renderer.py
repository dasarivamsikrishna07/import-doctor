"""Tests for MarkdownReportRenderer: section coverage, determinism, timestamp format."""

from __future__ import annotations

from importdoctor.application.reporting.markdown_report_renderer import MarkdownReportRenderer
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

_AT = 1_700_000_000.0  # 2023-11-14T22:13:20Z


def _report() -> Report:
    return Report(
        title="Data Quality Report",
        app_name="Import Doctor",
        app_version="1.0.0",
        generated_at=_AT,
        dataset=DatasetInfo(
            name="people.csv",
            row_count=3,
            column_count=2,
            columns=(
                ColumnStat("name", "string", 3, 0),
                ColumnStat("email", "string", 2, 1),
            ),
        ),
        total_issues=2,
        severity_counts=(SeverityCount("warning", 1), SeverityCount("error", 1)),
        rule_summary=(RuleSummaryRow("whitespace.trim", "validity", 1, 1, 3),),
        rule_reference=(
            RuleReferenceRow("whitespace.trim", "cell", "validity", "warning", "Trim | pipes"),
        ),
        import_info=ImportInfo("csv", "utf-8", ",", 3, 0, False),
        export_info=ExportInfo("/out/clean.csv", "csv", 3, 2, 1),
        health=HealthSummary(82.0, "Fair", 3, 2, (DimensionScoreRow("validity", 90.0),)),
    )


def test_all_required_sections_present() -> None:
    text = MarkdownReportRenderer().render(_report())
    for header in (
        "# Data Quality Report",
        "## System Information",
        "## Dataset Information",
        "## Statistics",
        "## Health Score",
        "## Severity Counts",
        "## Validation Summary",
        "## Import Information",
        "## Export Information",
        "## Rule Reference",
    ):
        assert header in text, header


def test_timestamp_is_utc_iso() -> None:
    text = MarkdownReportRenderer().render(_report())
    assert "2023-11-14T22:13:20Z" in text


def test_render_is_deterministic() -> None:
    renderer = MarkdownReportRenderer()
    assert renderer.render(_report()) == renderer.render(_report())


def test_pipes_are_escaped_in_tables() -> None:
    text = MarkdownReportRenderer().render(_report())
    assert "Trim \\| pipes" in text  # description pipe escaped so the table stays valid


def test_missing_export_shows_placeholder() -> None:
    report = _report()
    no_export = Report(
        title=report.title,
        app_name=report.app_name,
        app_version=report.app_version,
        generated_at=report.generated_at,
        dataset=report.dataset,
        total_issues=report.total_issues,
        severity_counts=report.severity_counts,
        rule_summary=report.rule_summary,
        rule_reference=report.rule_reference,
        import_info=report.import_info,
        export_info=None,
        health=report.health,
    )
    text = MarkdownReportRenderer().render(no_export)
    assert "_No export has been performed yet._" in text


def test_renderer_declares_format_and_extension() -> None:
    renderer = MarkdownReportRenderer()
    assert renderer.format_id == "markdown"
    assert renderer.extension == ".md"
