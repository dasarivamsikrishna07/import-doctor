"""Bundled UI assets and the accessors that find them.

Assets are read from the installed package rather than a path relative to the source tree, so
they resolve identically when running from a checkout and from a PyInstaller build (where the
files live inside the bundle).
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QIcon

_ASSET_DIR = Path(__file__).resolve().parent

#: The application mark. Multi-size .ico so Windows picks the right one per context.
ICON_FILE = _ASSET_DIR / "app.ico"


def app_icon() -> QIcon:
    """The application icon, or a null icon if the asset is missing.

    Returning null rather than raising keeps a packaging mistake from stopping the app from
    starting: a missing icon is a cosmetic fault, not a reason to refuse to run.
    """
    if not ICON_FILE.is_file():
        return QIcon()
    return QIcon(str(ICON_FILE))
