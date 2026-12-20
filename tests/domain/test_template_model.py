"""Tests for the Template domain model and ReadinessSummary."""

from __future__ import annotations

from importdoctor.domain.models.schema import ColumnSchema, Schema
from importdoctor.domain.models.template import ReadinessSummary, Template, TemplateMetadata


def _template() -> Template:
    schema = Schema(
        schema_id="t.obj",
        name="T Obj",
        version=1,
        columns=(ColumnSchema(name="Email", required=True, aliases=("e-mail",)),),
    )
    return Template(
        template_id="t.obj",
        system="Test System",
        object_name="Object",
        category="CRM",
        description="desc",
        icon="🎯",
        doc_url="https://example.com",
        metadata=TemplateMetadata(
            version=2, vendor="ACME", supported_product_version="X 2024", last_updated="2026-08-01"
        ),
        schema=schema,
    )


def test_display_name() -> None:
    assert _template().display_name == "Test System — Object"


def test_to_dict_from_dict_round_trip() -> None:
    original = _template()
    restored = Template.from_dict(original.to_dict())
    assert restored == original
    assert restored.metadata.version == 2
    email = restored.schema.column("Email")
    assert email is not None
    assert email.required is True


def test_from_dict_defaults_metadata() -> None:
    data = _template().to_dict()
    del data["metadata"]
    restored = Template.from_dict(data)
    assert restored.metadata.version == 1
    assert restored.metadata.vendor == ""


def test_readiness_ready_when_no_blockers_and_all_required_mapped() -> None:
    summary = ReadinessSummary(
        total_required=2,
        mapped_required=2,
        missing_required=(),
        unmapped_source_columns=("extra",),
        blockers=0,
        warnings=3,
    )
    assert summary.ready is True


def test_readiness_not_ready_with_blockers_or_missing() -> None:
    assert ReadinessSummary(2, 2, (), (), blockers=1, warnings=0).ready is False  # blocker present
    assert (
        ReadinessSummary(2, 1, ("X",), (), blockers=0, warnings=0).ready is False
    )  # required unmapped
