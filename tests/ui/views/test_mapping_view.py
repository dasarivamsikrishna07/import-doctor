"""UI tests for the column MappingView (edit, detect, statuses, signals)."""

from __future__ import annotations

from pytestqt.qtbot import QtBot

from importdoctor.application.services.schema_service import SchemaService
from importdoctor.domain.models.template import Template
from importdoctor.infrastructure.templates.builtin_catalog import BuiltinTemplateCatalog
from importdoctor.ui.views.mapping_view import MappingView


def _template() -> Template:
    template = BuiltinTemplateCatalog().get("hubspot.contacts")  # required: Email
    assert template is not None
    return template


def _view(qtbot: QtBot, sources: list[str]) -> tuple[MappingView, Template]:
    template = _template()
    mapping = SchemaService().map_headers(sources, template.schema)
    view = MappingView()
    qtbot.addWidget(view)
    view.set_context(template, sources, mapping)
    return view, template


def test_auto_mapped_required_shows_ok(qtbot: QtBot) -> None:
    view, _ = _view(qtbot, ["E-Mail Address", "First Name", "Junk"])
    assert view.status_text("Email") == "✓ Mapped"
    assert view.current_mapping().incoming_for("Email") == "E-Mail Address"


def test_unmapped_required_shows_missing(qtbot: QtBot) -> None:
    view, _ = _view(qtbot, ["Nothing Useful"])
    assert "Missing required" in view.status_text("Email")
    assert "Email" in view.current_mapping().unmapped_schema


def test_optional_unmapped_shows_dash(qtbot: QtBot) -> None:
    view, _ = _view(qtbot, ["E-Mail Address"])
    assert view.status_text("Phone Number") == "—"  # optional, unmapped


def test_duplicate_source_is_flagged(qtbot: QtBot) -> None:
    view, _ = _view(qtbot, ["E-Mail Address", "First Name"])
    # point First Name's dropdown at the same source already used by Email
    view.set_source("First Name", "E-Mail Address")
    assert "Duplicate" in view.status_text("Email")
    assert "Duplicate" in view.status_text("First Name")


def test_unused_sources_listed(qtbot: QtBot) -> None:
    view, _ = _view(qtbot, ["E-Mail Address", "Junk", "Extra"])
    assert "Junk" in view._unused.text()
    assert "Extra" in view._unused.text()


def test_manual_edit_updates_mapping_and_emits(qtbot: QtBot) -> None:
    view, _ = _view(qtbot, ["E-Mail Address", "Contact Number"])
    # "Contact Number" doesn't auto-map to Phone Number; assign it manually (a real change)
    with qtbot.waitSignal(view.mappingEdited, timeout=1000):
        view.set_source("Phone Number", "Contact Number")
    assert view.current_mapping().incoming_for("Phone Number") == "Contact Number"


def test_buttons_emit_signals(qtbot: QtBot) -> None:
    view, _ = _view(qtbot, ["E-Mail Address"])
    for button, signal in (
        (view._auto, view.autoMapRequested),
        (view._clear, view.clearRequested),
        (view._apply, view.applyRequested),
    ):
        with qtbot.waitSignal(signal, timeout=1000):
            button.click()
