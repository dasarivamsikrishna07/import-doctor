"""Tests for application-wide constants (entry-point group names are part of the
plugin contract and must not drift)."""

from __future__ import annotations

from importdoctor import constants


def test_entry_point_group_names_are_locked() -> None:
    assert constants.ENTRY_POINT_RULES == "importdoctor.rules"
    assert constants.ENTRY_POINT_FIXERS == "importdoctor.fixers"
    assert constants.ENTRY_POINT_PARSERS == "importdoctor.parsers"
    assert constants.ENTRY_POINT_EXPORTERS == "importdoctor.exporters"
    assert constants.ENTRY_POINT_SCHEMAS == "importdoctor.schemas"


def test_app_identity() -> None:
    assert constants.APP_ID == "importdoctor"
    assert constants.APP_NAME == "Import Doctor"
