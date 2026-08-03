"""Tests for the Markdown documentation/report generators."""

from __future__ import annotations

from importdoctor.application.engine.rule_engine import ValidationReport
from importdoctor.application.reporting.doc_generator import (
    rule_reference_markdown,
    system_info_markdown,
    validation_report_markdown,
)
from importdoctor.domain.models.health import Band, Dimension, HealthScore
from importdoctor.domain.models.issue import (
    Issue,
    Location,
    LocationScope,
    Severity,
)
from importdoctor.domain.rules.base import RuleMetadata, RuleScope


def _meta(rule_id: str) -> RuleMetadata:
    return RuleMetadata(
        rule_id=rule_id,
        title=rule_id.title(),
        category=RuleScope.CELL,
        dimension=Dimension.VALIDITY,
        default_severity=Severity.WARNING,
        description="Checks | things",
    )


def test_rule_reference_is_sorted_and_escaped() -> None:
    md = rule_reference_markdown([_meta("zeta"), _meta("alpha")])
    assert md.index("`alpha`") < md.index("`zeta`")  # sorted by id
    assert "Checks \\| things" in md  # pipe escaped for the table
    assert md.startswith("# Rule Reference")


def _issue(rule_id: str, sev: Severity) -> Issue:
    return Issue(rule_id, sev, "msg", Location(LocationScope.CELL, 0, "c"))


def test_validation_report_counts_and_health() -> None:
    report = ValidationReport(
        issues=(
            _issue("a", Severity.ERROR),
            _issue("a", Severity.WARNING),
            _issue("b", Severity.WARNING),
        ),
        rule_results=(),
    )
    health = HealthScore(
        overall=72.0,
        band=Band.FAIR,
        dimensions=(),
        total_rows=100,
        total_issues=3,
        computed_at=0.0,
        config_hash="x",
    )
    md = validation_report_markdown(report, health)
    assert "**Health:** 72 (Fair)" in md
    assert "**Total issues:** 3" in md
    assert "- Error: 1" in md
    assert "- Warning: 2" in md
    assert "| `a` | 2 |" in md


def test_validation_report_without_health() -> None:
    report = ValidationReport(issues=(), rule_results=())
    md = validation_report_markdown(report)
    assert "**Total issues:** 0" in md
    assert "Health" not in md


def test_system_info_sorted() -> None:
    md = system_info_markdown({"Python": "3.12", "App": "1.0"})
    assert md.index("**App:**") < md.index("**Python:**")
