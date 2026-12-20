"""Shared fixtures for UI tests: force Qt to run headless (offscreen).

All UI tests run under the ``offscreen`` Qt platform so they need no display server (CI / WSL).
The ``qapp`` / ``qtbot`` fixtures come from ``pytest-qt``; setting the platform before Qt is
imported guarantees headless creation.
"""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from importdoctor.ui.app.application import ImportDoctorApp

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(scope="session")
def qapp_cls() -> type[ImportDoctorApp]:
    """Use the real ImportDoctorApp as the test QApplication (exercises theme bootstrap)."""
    from importdoctor.ui.app.application import ImportDoctorApp

    return ImportDoctorApp


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Auto-tag every test under ``tests/ui/`` with the ``ui`` marker."""
    for item in items:
        if "/tests/ui/" in item.nodeid or item.nodeid.startswith("tests/ui/"):
            item.add_marker("ui")
