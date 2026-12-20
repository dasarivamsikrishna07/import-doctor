"""Tests for the About dialog.

A user has to be able to check what they are running before trusting it with a customer list,
and the privacy claim is the product's central promise — so it is stated where they can read it.
"""

from __future__ import annotations

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel
from pytestqt.qtbot import QtBot

from importdoctor.constants import APP_NAME, SUPPORT_EMAIL
from importdoctor.ui.dialogs.about_dialog import AboutDialog


def test_shows_the_running_version(qtbot: QtBot) -> None:
    dialog = AboutDialog("1.2.3", None)
    qtbot.addWidget(dialog)

    assert dialog.version_text() == "Version 1.2.3"
    assert APP_NAME in dialog.windowTitle()


def test_version_is_selectable_so_it_can_be_pasted_into_a_support_message(qtbot: QtBot) -> None:
    dialog = AboutDialog("1.2.3", None)
    qtbot.addWidget(dialog)

    label = dialog.findChild(QLabel, "AboutVersion")

    assert label is not None
    assert bool(label.textInteractionFlags() & Qt.TextInteractionFlag.TextSelectableByMouse)


def test_states_the_privacy_promise(qtbot: QtBot) -> None:
    """Offline is the product's central claim; a claim nobody can see is worth little."""
    dialog = AboutDialog("1.2.3", None)
    qtbot.addWidget(dialog)

    privacy = dialog.findChild(QLabel, "AboutPrivacy")

    assert privacy is not None
    text = privacy.text().lower()
    assert "never leaves this computer" in text
    assert "telemetry" in text


def test_credits_qt_under_the_lgpl(qtbot: QtBot) -> None:
    """Attribution is an LGPL-3.0 obligation, not a courtesy."""
    dialog = AboutDialog("1.2.3", None)
    qtbot.addWidget(dialog)

    attribution = dialog.findChild(QLabel, "AboutAttribution")

    assert attribution is not None
    text = attribution.text()
    assert "Qt" in text and "PySide6" in text
    assert "Lesser General Public License" in text


def test_names_the_copyright_holder(qtbot: QtBot) -> None:
    dialog = AboutDialog("1.2.3", None)
    qtbot.addWidget(dialog)

    holder = dialog.findChild(QLabel, "AboutCopyright")

    assert holder is not None
    assert "Vamsi Krishna Dasari" in holder.text()


def test_every_legal_document_can_be_read_from_the_app(qtbot: QtBot) -> None:
    """LGPL-3.0 requires the user be able to read the licence of the Qt libraries they run."""
    from importdoctor.ui.assets import LegalDocument, read_legal_document

    for document in LegalDocument:
        text = read_legal_document(document)
        assert "was not found in this installation" not in text, f"{document.value} missing"
        assert len(text) > 200


def test_a_missing_legal_document_explains_itself_instead_of_crashing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The About dialog must open even from a broken build."""
    import importdoctor.ui.assets as assets
    from importdoctor.ui.assets import LegalDocument

    monkeypatch.setattr(assets, "legal_document_path", lambda document: None)
    text = assets.read_legal_document(LegalDocument.EULA)

    assert "was not found in this installation" in text
    # Read from the constant, not a literal: the address moves to a company domain one day and
    # this assertion must follow it rather than pinning the old one.
    assert SUPPORT_EMAIL in text
