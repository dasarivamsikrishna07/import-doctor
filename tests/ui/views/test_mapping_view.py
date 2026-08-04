"""UI tests for the column MappingView (edit, detect, statuses, signals)."""

from __future__ import annotations

from importdoctor.application.services.schema_service import SchemaService
from importdoctor.infrastructure.templates.builtin_catalog import BuiltinTemplateCatalog
from importdoctor.ui.views.mapping_view import MappingView


def _template():
    return BuiltinTemplateCatalog().get("hubspot.contacts")  # required: Email


def _view(qtbot, sources):
    template = _template()
    mapping = SchemaService().map_headers(sources, template.schema)
    view = MappingView()
    qtbot.addWidget(view)
    view.set_context(template, sources, mapping)
    return view, template


def test_auto_mapped_required_shows_ok(qtbot) -> None:
    view, _ = _view(qtbot, ["E-Mail Address", "First Name", "Junk"])
    assert view.status_text("Email") == "✓ Mapped"
    assert view.current_mapping().incoming_for("Email") == "E-Mail Address"


def test_unmapped_required_shows_missing(qtbot) -> None:
    view, _ = _view(qtbot, ["Nothing Useful"])
    assert "Missing required" in view.status_text("Email")
    assert "Email" in view.current_mapping().unmapped_schema


def test_optional_unmapped_shows_dash(qtbot) -> None:
    view, _ = _view(qtbot, ["E-Mail Address"])
    assert view.status_text("Phone Number") == "—"  # optional, unmapped


def test_duplicate_source_is_flagged(qtbot) -> None:
    view, _ = _view(qtbot, ["E-Mail Address", "First Name"])
    # point First Name's dropdown at the same source already used by Email
    view.set_source("First Name", "E-Mail Address")
    assert "Duplicate" in view.status_text("Email")
    assert "Duplicate" in view.status_text("First Name")


def test_unused_sources_listed(qtbot) -> None:
    view, _ = _view(qtbot, ["E-Mail Address", "Junk", "Extra"])
    assert "Junk" in view._unused.text()
    assert "Extra" in view._unused.text()


def test_manual_edit_updates_mapping_and_emits(qtbot) -> None:
    view, _ = _view(qtbot, ["E-Mail Address", "Contact Number"])
    # "Contact Number" doesn't auto-map to Phone Number; assign it manually (a real change)
    with qtbot.waitSignal(view.mappingEdited, timeout=1000):
        view.set_source("Phone Number", "Contact Number")
    assert view.current_mapping().incoming_for("Phone Number") == "Contact Number"


def test_buttons_emit_signals(qtbot) -> None:
    view, _ = _view(qtbot, ["E-Mail Address"])
    for button, signal in (
        (view._auto, view.autoMapRequested),
        (view._clear, view.clearRequested),
        (view._apply, view.applyRequested),
    ):
        with qtbot.waitSignal(signal, timeout=1000):
            button.click()
