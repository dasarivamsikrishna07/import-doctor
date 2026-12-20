"""The bundled asset accessors."""

from __future__ import annotations

import pytest
from PySide6.QtWidgets import QApplication

from importdoctor.ui.assets import ICON_FILE, app_icon


def test_icon_ships_with_the_package(qapp: QApplication) -> None:
    assert ICON_FILE.is_file()


def test_icon_carries_every_size_windows_asks_for(qapp: QApplication) -> None:
    """Windows picks a different size for the taskbar, alt-tab, Explorer and the installer."""
    sizes = {size.width() for size in app_icon().availableSizes()}
    assert {16, 32, 48, 256} <= sizes


def test_a_missing_icon_does_not_stop_the_app_starting(
    qapp: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A packaging slip should be cosmetic, never a refusal to run."""
    from pathlib import Path

    import importdoctor.ui.assets as assets

    monkeypatch.setattr(assets, "ICON_FILE", Path("no/such/file.ico"))
    assert assets.app_icon().isNull()
