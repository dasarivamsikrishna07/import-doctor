"""``AboutDialog``: who made this, which version, and what it promises about your data.

Every desktop product needs somewhere a user can check what they are running before they trust
it with a customer list. This one also states the privacy guarantee plainly, because "offline"
is the product's central claim and a claim nobody can see is worth little.

A dumb view: it renders the strings it is given and knows nothing about services.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from importdoctor.constants import APP_NAME

_TAGLINE = "Import, check, and repair spreadsheets before they reach your systems."

_PRIVACY = (
    "Your data never leaves this computer. Import Doctor does no network access, "
    "sends no telemetry, and keeps its logs and reports on this machine only."
)


class AboutDialog(QDialog):
    """A small, informational dialog: name, version, purpose, and the privacy promise."""

    def __init__(self, app_version: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("AboutDialog")
        self.setWindowTitle(f"About {APP_NAME}")
        self.setModal(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 16)
        layout.setSpacing(12)

        name = QLabel(APP_NAME, self)
        name.setObjectName("AboutTitle")
        name.setAccessibleName("Application name")
        layout.addWidget(name)

        version = QLabel(f"Version {app_version}", self)
        version.setObjectName("AboutVersion")
        version.setAccessibleName("Application version")
        # Selectable so a user can copy the version into a support message.
        version.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(version)

        tagline = QLabel(_TAGLINE, self)
        tagline.setWordWrap(True)
        layout.addWidget(tagline)

        privacy = QLabel(_PRIVACY, self)
        privacy.setObjectName("AboutPrivacy")
        privacy.setWordWrap(True)
        privacy.setAccessibleName("Privacy statement")
        layout.addWidget(privacy)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, parent=self)
        buttons.rejected.connect(self.reject)
        buttons.accepted.connect(self.accept)
        layout.addWidget(buttons)

        self._version_label = version

    def version_text(self) -> str:
        """The rendered version line (used by tests and support tooling)."""
        return self._version_label.text()
