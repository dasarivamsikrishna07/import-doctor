"""Target-system template use case: list templates, auto-map, and validate ('prepare').

Qt-free. Composes a :class:`TemplateProvider` (the catalog) with the existing
:class:`SchemaService` — the template's :class:`Schema` drives auto-mapping (via header aliases)
and validation (missing-required, type/format/enum/range/length, uniqueness). ``prepare`` is
**read-only**: it returns the proposed :class:`HeaderMapping`, the validation report, and a
:class:`ReadinessSummary` ('Ready for Import'). The mapping is what a later mapping step applies,
and issues are keyed by ``rule_id`` so repair fixers attach later — no redesign needed.
"""

from __future__ import annotations

from dataclasses import dataclass

from importdoctor.application.engine.rule_engine import ValidationReport
from importdoctor.application.services.normalization_service import NormalizationService
from importdoctor.application.services.schema_service import SchemaService
from importdoctor.domain.models.dataset import Dataset
from importdoctor.domain.models.issue import Severity
from importdoctor.domain.models.schema import HeaderMapping
from importdoctor.domain.models.template import ReadinessSummary, Template
from importdoctor.domain.ports import CancellationToken, TemplateProvider


@dataclass(frozen=True, slots=True)
class PreparationResult:
    """The outcome of preparing a dataset against a template (read-only)."""

    template: Template
    mapping: HeaderMapping
    report: ValidationReport
    readiness: ReadinessSummary


class TemplateService:
    """Lists templates and prepares datasets against them (auto-map + validate)."""

    def __init__(
        self,
        provider: TemplateProvider,
        schema_service: SchemaService,
        normalization: NormalizationService | None = None,
    ) -> None:
        self._provider = provider
        self._schema = schema_service
        self._normalization = normalization

    def list_templates(self) -> tuple[Template, ...]:
        return self._provider.list()

    def templates_by_category(self) -> dict[str, tuple[Template, ...]]:
        """Templates grouped by category (categories sorted; order within preserved)."""
        grouped: dict[str, list[Template]] = {}
        for template in self._provider.list():
            grouped.setdefault(template.category, []).append(template)
        return {category: tuple(grouped[category]) for category in sorted(grouped)}

    def get(self, template_id: str) -> Template | None:
        return self._provider.get(template_id)

    def auto_map(self, dataset: Dataset, template: Template) -> HeaderMapping:
        """Bind the dataset's headers to the template's columns (exact → alias → normalized)."""
        return self._schema.map_headers([c.name for c in dataset.columns], template.schema)

    def prepare(
        self,
        dataset: Dataset,
        template: Template,
        mapping: HeaderMapping | None = None,
        cancel: CancellationToken | None = None,
    ) -> PreparationResult:
        """Auto-map (unless a mapping is given) and validate; return report + readiness."""
        resolved = mapping or self.auto_map(dataset, template)
        report = self._schema.validate_report(dataset, template.schema, resolved, cancel)
        if self._normalization is not None:
            # Add normalization suggestions (WARNING) — the "Suggest Repairs" journey step.
            suggestions = self._normalization.detect(dataset, template.schema, resolved)
            report = ValidationReport(
                issues=(*report.issues, *suggestions), rule_results=report.rule_results
            )
        readiness = _readiness(template, resolved, report)
        return PreparationResult(
            template=template, mapping=resolved, report=report, readiness=readiness
        )


def _readiness(
    template: Template, mapping: HeaderMapping, report: ValidationReport
) -> ReadinessSummary:
    required = [column.name for column in template.schema.columns if column.required]
    missing = tuple(name for name in required if mapping.incoming_for(name) is None)
    blockers = sum(1 for issue in report.issues if issue.severity is Severity.ERROR)
    warnings = sum(1 for issue in report.issues if issue.severity is Severity.WARNING)
    return ReadinessSummary(
        total_required=len(required),
        mapped_required=len(required) - len(missing),
        missing_required=missing,
        unmapped_source_columns=mapping.unmapped_incoming,
        blockers=blockers,
        warnings=warnings,
    )
