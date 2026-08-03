"""Deterministic Markdown generators for rule docs, validation reports, and system info.

Pure functions (no Qt, no I/O): given domain data they return Markdown text a caller can save or
display. Deterministic — rules are sorted by id, issues grouped stably (ADR-001). Thin-spec module
(Module 39); see ``docs/07-quality/06-documentation-generator.md``.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from importdoctor.application.engine.rule_engine import ValidationReport
from importdoctor.domain.models.health import HealthScore
from importdoctor.domain.models.issue import Severity
from importdoctor.domain.rules.base import RuleMetadata


def rule_reference_markdown(rules: Sequence[RuleMetadata]) -> str:
    """Render a reference table of rules (sorted by id) from their metadata."""
    lines = [
        "# Rule Reference",
        "",
        "| Rule | Category | Dimension | Severity | Description |",
        "|---|---|---|---|---|",
    ]
    for meta in sorted(rules, key=lambda m: m.rule_id):
        desc = meta.description.replace("|", "\\|")
        lines.append(
            f"| `{meta.rule_id}` | {meta.category.value} | {meta.dimension.value} "
            f"| {meta.default_severity.value} | {desc} |"
        )
    lines.append("")
    return "\n".join(lines)


def validation_report_markdown(report: ValidationReport, health: HealthScore | None = None) -> str:
    """Render a validation summary: health, per-severity counts, and per-rule totals."""
    lines = ["# Validation Report", ""]
    if health is not None and health.overall is not None:
        band = health.band.value if health.band is not None else ""
        lines += [f"**Health:** {health.overall:.0f} ({band})", ""]

    by_severity: dict[Severity, int] = {sev: 0 for sev in Severity}
    by_rule: dict[str, int] = {}
    for issue in report.issues:
        by_severity[issue.severity] += 1
        by_rule[issue.rule_id] = by_rule.get(issue.rule_id, 0) + 1

    lines += [f"**Total issues:** {len(report.issues):,}", ""]
    lines += ["## By severity", ""]
    for sev in Severity:
        lines.append(f"- {sev.value.title()}: {by_severity[sev]:,}")
    lines += ["", "## By rule", "", "| Rule | Issues |", "|---|---|"]
    for rule_id in sorted(by_rule):
        lines.append(f"| `{rule_id}` | {by_rule[rule_id]:,} |")
    lines.append("")
    return "\n".join(lines)


def system_info_markdown(info: Mapping[str, str]) -> str:
    """Render a system-info block (values injected by the caller; no environment reads here)."""
    lines = ["# System Information", ""]
    for key in sorted(info):
        lines.append(f"- **{key}:** {info[key]}")
    lines.append("")
    return "\n".join(lines)
