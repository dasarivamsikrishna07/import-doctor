"""``AboutDialog``: who made this, which version, and what it promises about your data.

Every desktop product needs somewhere a user can check what they are running before they trust
it with a customer list. This one also states the privacy guarantee plainly, because "offline"
is the product's central claim and a claim nobody can see is worth little.

A dumb view: it renders the strings it is given and knows nothing about services.
"""

from __future__ import annotations

from functools import partial

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QLabel,
    QPlainTextEdit,
    QVBoxLayout,
    QWidget,
)

from importdoctor.constants import APP_NAME, SUPPORT_EMAIL
from importdoctor.ui.assets import LegalDocument, read_legal_document

_TAGLINE = "Import, check, and repair spreadsheets before they reach your systems."

_COPYRIGHT = "Copyright © 2026 Vamsi Krishna Dasari. All rights reserved."

#: Attribution is an LGPL-3.0 obligation, not a courtesy: a user of this product has the right
#: to know it is built on Qt and to read that licence.
_ATTRIBUTION = (
    "Built with Qt via PySide6, used under the GNU Lesser General Public License v3.0. "
    "See Third-party notices for the full list of components and their licences."
)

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

        # Support address comes from constants so moving to a dedicated domain later is one edit.
        support = QLabel(f"Support: {SUPPORT_EMAIL}", self)
        support.setObjectName("AboutSupport")
        support.setAccessibleName("Support contact")
        support.setTextInteractionFlags(support.textInteractionFlags().TextSelectableByMouse)
        layout.addWidget(support)

        copyright_label = QLabel(_COPYRIGHT, self)
        copyright_label.setObjectName("AboutCopyright")
        copyright_label.setAccessibleName("Copyright")
        layout.addWidget(copyright_label)

        attribution = QLabel(_ATTRIBUTION, self)
        attribution.setObjectName("AboutAttribution")
        attribution.setWordWrap(True)
        attribution.setAccessibleName("Third-party attribution")
        layout.addWidget(attribution)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, parent=self)
        for label, document in (
            ("Licence", LegalDocument.LICENSE),
            ("Terms", LegalDocument.EULA),
            ("Privacy", LegalDocument.PRIVACY),
            ("Third-party notices", LegalDocument.THIRD_PARTY),
        ):
            button = buttons.addButton(label, QDialogButtonBox.ButtonRole.ActionRole)
            button.setAccessibleName(f"Read the {label.lower()}")
            button.clicked.connect(partial(self._show_document, document, label))
        buttons.rejected.connect(self.reject)
        buttons.accepted.connect(self.accept)
        layout.addWidget(buttons)

        self._version_label = version

    def version_text(self) -> str:
        """The rendered version line (used by tests and support tooling)."""
        return self._version_label.text()

    def _show_document(self, document: LegalDocument, title: str) -> None:
        """Open a legal text in a scrollable, selectable window."""
        text = read_legal_document(document)
        viewer = QDialog(self)
        viewer.setWindowTitle(title)
        viewer.resize(720, 560)
        viewer.setModal(True)
        body = QVBoxLayout(viewer)
        browser = QPlainTextEdit(viewer)
        browser.setPlainText(text)
        browser.setReadOnly(True)
        browser.setAccessibleName(f"{title} text")
        # A monospaced view keeps the licence text laid out as its authors wrote it.
        browser.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        body.addWidget(browser)
        close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, parent=viewer)
        close.rejected.connect(viewer.reject)
        body.addWidget(close)
        viewer.exec()
