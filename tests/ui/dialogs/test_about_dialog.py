"""Tests for the About dialog.

A user has to be able to check what they are running before trusting it with a customer list,
and the privacy claim is the product's central promise — so it is stated where they can read it.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel

from importdoctor.constants import APP_NAME
from importdoctor.ui.dialogs.about_dialog import AboutDialog


def test_shows_the_running_version(qtbot) -> None:
    dialog = AboutDialog("1.2.3", None)
    qtbot.addWidget(dialog)

    assert dialog.version_text() == "Version 1.2.3"
    assert APP_NAME in dialog.windowTitle()


def test_version_is_selectable_so_it_can_be_pasted_into_a_support_message(qtbot) -> None:
    dialog = AboutDialog("1.2.3", None)
    qtbot.addWidget(dialog)

    label = dialog.findChild(QLabel, "AboutVersion")

    assert label is not None
    assert bool(label.textInteractionFlags() & Qt.TextInteractionFlag.TextSelectableByMouse)


def test_states_the_privacy_promise(qtbot) -> None:
    """Offline is the product's central claim; a claim nobody can see is worth little."""
    dialog = AboutDialog("1.2.3", None)
    qtbot.addWidget(dialog)

    privacy = dialog.findChild(QLabel, "AboutPrivacy")

    assert privacy is not None
    text = privacy.text().lower()
    assert "never leaves this computer" in text
    assert "telemetry" in text
