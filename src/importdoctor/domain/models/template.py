"""Target-system template model.

A :class:`Template` is a curated, versioned description of a business system's import object
(e.g. QuickBooks Customers, Salesforce Leads): display metadata plus a reusable :class:`Schema`
that carries the expected columns, requiredness, types, constraints, and header ``aliases`` used
for auto-mapping. Templates are pure data (deterministic, offline) and are provided by a
:class:`~importdoctor.domain.ports.TemplateProvider` (built-in catalog today; plugins later).

The model is designed for the whole customer journey — *choose → auto-map → validate → repair →
ready for import*. Task 1 implements choose/map/validate; the :class:`HeaderMapping` a preparation
produces is what a later mapping step applies, and validation issues are keyed by ``rule_id`` so
repair fixers can attach without any model change.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from importdoctor.domain.models.schema import Schema


@dataclass(frozen=True, slots=True)
class TemplateMetadata:
    """Versioning/provenance so templates can evolve independently of the app."""

    version: int  # template-definition version (bump when the schema/aliases change)
    vendor: str  # e.g. "Intuit", "Salesforce"
    supported_product_version: str  # free text, e.g. "QuickBooks Online 2024"
    last_updated: str  # ISO date (static string; no clock read — deterministic)


@dataclass(frozen=True, slots=True)
class Template:
    """A target-system import template (display metadata + reusable :class:`Schema`)."""

    template_id: str  # stable id, e.g. "quickbooks.customers"
    system: str  # "QuickBooks Online"
    object_name: str  # "Customers"
    category: str  # grouping in the picker, e.g. "Accounting"
    description: str
    icon: str  # emoji/short tag (offline — no remote logos)
    doc_url: str  # vendor import-doc URL, shown as text (never fetched)
    metadata: TemplateMetadata
    schema: Schema

    @property
    def display_name(self) -> str:
        return f"{self.system} — {self.object_name}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "template_id": self.template_id,
            "system": self.system,
            "object_name": self.object_name,
            "category": self.category,
            "description": self.description,
            "icon": self.icon,
            "doc_url": self.doc_url,
            "metadata": {
                "version": self.metadata.version,
                "vendor": self.metadata.vendor,
                "supported_product_version": self.metadata.supported_product_version,
                "last_updated": self.metadata.last_updated,
            },
            "schema": self.schema.to_dict(),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Template:
        md = data.get("metadata", {})
        return cls(
            template_id=str(data["template_id"]),
            system=str(data["system"]),
            object_name=str(data["object_name"]),
            category=str(data["category"]),
            description=str(data.get("description", "")),
            icon=str(data.get("icon", "")),
            doc_url=str(data.get("doc_url", "")),
            metadata=TemplateMetadata(
                version=int(md.get("version", 1)),
                vendor=str(md.get("vendor", "")),
                supported_product_version=str(md.get("supported_product_version", "")),
                last_updated=str(md.get("last_updated", "")),
            ),
            schema=Schema.from_dict(data["schema"]),
        )


@dataclass(frozen=True, slots=True)
class ReadinessSummary:
    """How ready a dataset is to import against a template (the 'Ready for Import' state)."""

    total_required: int
    mapped_required: int
    missing_required: tuple[str, ...]  # required template columns with no source column
    unmapped_source_columns: tuple[str, ...]  # source columns not matched to any template field
    blockers: int  # ERROR-severity issues (must fix before import)
    warnings: int  # WARNING-severity issues

    @property
    def ready(self) -> bool:
        """True when nothing blocks the import (all required mapped and zero blockers)."""
        return self.blockers == 0 and self.mapped_required == self.total_required
