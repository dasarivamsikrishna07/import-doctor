"""``LicenseDialog``: show the current entitlement and activate a licence key.

Activation is a paste, not a login. The key is verified locally and written beside the settings;
nothing is sent anywhere, which is the whole reason the product can promise it works offline.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from importdoctor.constants import SUPPORT_EMAIL
from importdoctor.domain.models.license import Edition, License, LicenseType

#: (key text) -> (license, accepted, reason). Supplied by the composition root so this
#: dialog never reaches into infrastructure -- the UI layer may not import it.
Verifier = Callable[[str], tuple[License, bool, str]]

_PROMPT = "Paste the licence key from your purchase email:"


def describe(license_: License, days_left: int | None = None) -> str:
    """One line stating what the user is entitled to today."""
    if license_.edition is Edition.FREE:
        return "Free edition — all core checking, repair and export are available."
    tier = license_.edition.value.title()
    who = f" · licensed to {license_.customer}" if license_.customer else ""
    if license_.license_type is LicenseType.TRIAL:
        days = "expires today" if days_left == 0 else f"{days_left} day(s) remaining"
        return f"{tier} trial — {days}{who}"
    return f"{tier} edition — perpetual licence{who}"


class LicenseDialog(QDialog):
    """Displays the active entitlement and accepts a new licence key."""

    def __init__(
        self,
        license_: License,
        license_path: Path,
        verify: Verifier,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Licence")
        self.resize(560, 320)
        self._path = license_path
        self._verify = verify
        self._accepted_license: License | None = None

        layout = QVBoxLayout(self)

        self._status = QLabel(describe(license_), self)
        self._status.setObjectName("PanelTitle")
        self._status.setWordWrap(True)
        layout.addWidget(self._status)

        offline = QLabel(
            "Your licence is checked on this computer. Import Doctor never contacts a "
            "licence server, and no information about your data or your usage is sent anywhere.",
            self,
        )
        offline.setObjectName("AppSubtitle")
        offline.setWordWrap(True)
        layout.addWidget(offline)

        layout.addWidget(QLabel(_PROMPT, self))
        self._entry = QPlainTextEdit(self)
        self._entry.setAccessibleName("Licence key")
        self._entry.setPlaceholderText("Paste your licence key here")
        layout.addWidget(self._entry, 1)

        help_line = QLabel(f"Lost your key? Email {SUPPORT_EMAIL}", self)
        help_line.setObjectName("AppSubtitle")
        help_line.setTextInteractionFlags(help_line.textInteractionFlags().TextSelectableByMouse)
        layout.addWidget(help_line)

        row = QHBoxLayout()
        self._activate = QPushButton("Activate", self)
        self._activate.setObjectName("PrimaryAction")
        self._activate.setStatusTip("Check this key and unlock the edition it grants")
        self._activate.clicked.connect(self._on_activate)
        row.addWidget(self._activate)
        row.addStretch(1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, parent=self)
        buttons.rejected.connect(self.reject)
        row.addWidget(buttons)
        layout.addLayout(row)

    @property
    def activated_license(self) -> License | None:
        """The licence installed during this dialog, if any."""
        return self._accepted_license

    def _on_activate(self) -> None:
        text = self._entry.toPlainText().strip()
        if not text:
            return
        license_, accepted, reason = self._verify(text)
        if not accepted:
            # State the refusal plainly and give them somewhere to go; a licence problem is
            # frustrating enough without an error code.
            QMessageBox.warning(
                self,
                "That key was not accepted",
                f"{reason}\n\nCheck you pasted the whole key, or email {SUPPORT_EMAIL}.",
            )
            return
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            self._path.write_text(text, encoding="utf-8")
        except OSError as exc:
            QMessageBox.warning(
                self,
                "The licence could not be saved",
                f"The key is valid but could not be written to {self._path}.\n\n{exc}",
            )
            return
        self._accepted_license = license_
        self._status.setText(describe(license_))
        QMessageBox.information(self, "Licence activated", f"{describe(license_)}\n\nThank you.")
        self.accept()
