"""Tests for the bundled template catalog."""

from __future__ import annotations

from importdoctor.infrastructure.templates.builtin_catalog import BuiltinTemplateCatalog

_EXPECTED_IDS = {
    "quickbooks.customers",
    "salesforce.leads",
    "shopify.products",
    "workday.workers",
    "hubspot.contacts",
}


def test_loads_all_bundled_templates() -> None:
    catalog = BuiltinTemplateCatalog()
    ids = {t.template_id for t in catalog.list()}
    assert _EXPECTED_IDS <= ids


def test_deterministic_order_by_category_then_system() -> None:
    a = [t.template_id for t in BuiltinTemplateCatalog().list()]
    b = [t.template_id for t in BuiltinTemplateCatalog().list()]
    assert a == b
    keys = [(t.category, t.system, t.object_name) for t in BuiltinTemplateCatalog().list()]
    assert keys == sorted(keys)


def test_every_template_has_metadata_and_required_columns() -> None:
    for t in BuiltinTemplateCatalog().list():
        assert t.metadata.vendor  # provenance present
        assert t.metadata.version >= 1
        assert t.metadata.last_updated
        assert t.schema.columns  # non-empty schema
        assert any(c.required for c in t.schema.columns)  # each template has required fields
        assert any(c.aliases for c in t.schema.columns)  # aliases exist for auto-mapping


def test_get_known_and_unknown() -> None:
    catalog = BuiltinTemplateCatalog()
    known = catalog.get("hubspot.contacts")
    assert known is not None
    assert known.object_name == "Contacts"
    assert catalog.get("does.not.exist") is None
