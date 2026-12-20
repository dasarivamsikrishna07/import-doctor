"""Tests for TemplateService: listing/grouping, auto-mapping, prepare, readiness."""

from __future__ import annotations

from importdoctor.application.services.schema_service import SchemaService
from importdoctor.application.services.template_service import TemplateService
from importdoctor.infrastructure.templates.builtin_catalog import BuiltinTemplateCatalog
from tests.fakes.fake_dataset import FakeDataset


def _service() -> TemplateService:
    return TemplateService(BuiltinTemplateCatalog(), SchemaService())


def test_list_and_group_by_category() -> None:
    service = _service()
    assert len(service.list_templates()) >= 5
    grouped = service.templates_by_category()
    assert {"Accounting", "CRM", "eCommerce", "HR"} <= set(grouped)
    assert list(grouped) == sorted(grouped)  # categories sorted deterministically
    assert any(t.template_id == "hubspot.contacts" for t in grouped["CRM"])


def test_auto_map_matches_messy_headers() -> None:
    service = _service()
    template = service.get("quickbooks.customers")
    assert template is not None
    dataset = FakeDataset(["Customer Name", "E-Mail", "Phone Number"], [["Acme", "a@b.com", "123"]])
    mapping = service.auto_map(dataset, template)
    assert mapping.incoming_for("Customer") == "Customer Name"  # alias match
    assert mapping.incoming_for("Email") == "E-Mail"  # alias (case-insensitive)
    assert mapping.incoming_for("Phone") == "Phone Number"  # alias match


def test_prepare_clean_file_is_ready() -> None:
    service = _service()
    template = service.get("hubspot.contacts")  # required: Email
    assert template is not None
    dataset = FakeDataset(["Email", "First Name"], [["a@b.com", "Al"], ["c@d.com", "Bo"]])
    result = service.prepare(dataset, template)
    assert result.readiness.ready is True
    assert result.readiness.blockers == 0
    assert result.readiness.mapped_required == result.readiness.total_required


def test_prepare_flags_bad_email_as_blocker() -> None:
    service = _service()
    template = service.get("hubspot.contacts")
    assert template is not None
    dataset = FakeDataset(["E-Mail Address", "First Name"], [["not-an-email", "Al"]])
    result = service.prepare(dataset, template)
    assert result.mapping.incoming_for("Email") == "E-Mail Address"  # required is mapped
    assert result.readiness.mapped_required == 1
    assert result.readiness.blockers >= 1  # invalid email is an ERROR
    assert result.readiness.ready is False
    assert any(i.rule_id == "validity.type_mismatch" for i in result.report.issues)


def test_prepare_missing_required_column() -> None:
    service = _service()
    template = service.get("hubspot.contacts")  # Email required
    assert template is not None
    dataset = FakeDataset(["Full Name"], [["Alice"]])
    result = service.prepare(dataset, template)
    assert "Email" in result.readiness.missing_required
    assert result.readiness.ready is False
    assert "Full Name" in result.readiness.unmapped_source_columns
    assert any(i.rule_id == "structure.header_mismatch" for i in result.report.issues)


def test_prepare_is_deterministic_and_read_only() -> None:
    service = _service()
    template = service.get("salesforce.leads")
    assert template is not None
    dataset = FakeDataset(["Last Name", "Company"], [["Smith", "Acme"]])
    before = [dataset.get(0, c) for c in ("Last Name", "Company")]
    first = service.prepare(dataset, template)
    second = service.prepare(dataset, template)
    after = [dataset.get(0, c) for c in ("Last Name", "Company")]
    assert before == after  # read-only
    assert first.readiness == second.readiness  # deterministic
    assert [i.message for i in first.report.issues] == [i.message for i in second.report.issues]
