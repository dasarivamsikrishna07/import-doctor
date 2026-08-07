"""Bundled UI assets and legal texts, and the accessors that find them.

Assets resolve identically when running from a source checkout and from a PyInstaller build,
where the files sit beside the executable rather than next to this module. Both locations are
searched, because a legal text that cannot be displayed is a compliance failure, not a cosmetic
one — LGPL-3.0 requires the user be able to read the licence of the Qt libraries they are
running.
"""

from __future__ import annotations

import sys
from enum import Enum
from pathlib import Path

from PySide6.QtGui import QIcon

from importdoctor.constants import SUPPORT_EMAIL

_ASSET_DIR = Path(__file__).resolve().parent

#: The application mark. Multi-size .ico so Windows picks the right one per context.
ICON_FILE = _ASSET_DIR / "app.ico"


class LegalDocument(Enum):
    """A legal text shipped with the product, named by its file."""

    LICENSE = "LICENSE.txt"
    EULA = "EULA.txt"
    PRIVACY = "PRIVACY.md"
    THIRD_PARTY = "THIRD-PARTY-NOTICES.txt"
    LGPL = "licenses/LGPL-3.0.txt"
    GPL = "licenses/GPL-3.0.txt"


def app_icon() -> QIcon:
    """The application icon, or a null icon if the asset is missing.

    Returning null rather than raising keeps a packaging mistake from stopping the app from
    starting: a missing icon is a cosmetic fault, not a reason to refuse to run.
    """
    if not ICON_FILE.is_file():
        return QIcon()
    return QIcon(str(ICON_FILE))


def _search_roots() -> list[Path]:
    """Where a legal text may live, most specific first.

    In a PyInstaller build the files are placed beside the executable; in a checkout they are
    at the repository root, four levels above this module.
    """
    roots: list[Path] = []
    bundle = getattr(sys, "_MEIPASS", None)
    if bundle:
        roots.append(Path(bundle))
    roots.append(Path(sys.executable).resolve().parent)
    roots.append(_ASSET_DIR.parents[3])  # repository root from src/importdoctor/ui/assets
    return roots


def legal_document_path(document: LegalDocument) -> Path | None:
    """Where ``document`` actually is, or ``None`` if it did not ship."""
    for root in _search_roots():
        candidate = root / document.value
        if candidate.is_file():
            return candidate
    return None


def read_legal_document(document: LegalDocument) -> str:
    """The text of ``document``, or an explanation of where it should have been.

    Never raises: the About dialog must open even from a broken build, and telling the user
    the file is missing is more useful than a stack trace.
    """
    path = legal_document_path(document)
    if path is None:
        return (
            f"{document.value} was not found in this installation.\n\n"
            "This is a packaging fault. The document is part of the product and should have "
            "shipped alongside the application.\n\n"
            f"Please contact {SUPPORT_EMAIL} and quote the version shown in "
            "the About dialog."
        )
    return path.read_text(encoding="utf-8", errors="replace")
