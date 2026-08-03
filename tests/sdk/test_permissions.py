"""Tests for the plugin permissions model (defaults deny)."""

from __future__ import annotations

import pytest

from importdoctor.sdk.permissions import FilesystemAccess, Permissions


def test_defaults_deny() -> None:
    perms = Permissions()
    assert perms.network is False
    assert perms.filesystem is FilesystemAccess.NONE
    assert perms.requires_trust_prompt is False


def test_from_manifest_none_is_deny() -> None:
    assert Permissions.from_manifest(None) == Permissions()


def test_from_manifest_selected_filesystem() -> None:
    perms = Permissions.from_manifest({"network": False, "filesystem": "selected"})
    assert perms.filesystem is FilesystemAccess.SELECTED
    assert perms.requires_trust_prompt is False


def test_from_manifest_scoped_read_requires_trust() -> None:
    perms = Permissions.from_manifest({"filesystem": "read:/data/reports"})
    assert perms.filesystem is FilesystemAccess.READ
    assert perms.filesystem_scope == "/data/reports"
    assert perms.requires_trust_prompt is True


def test_network_true_requires_trust() -> None:
    assert Permissions.from_manifest({"network": True}).requires_trust_prompt is True


def test_bad_network_type_rejected() -> None:
    with pytest.raises(ValueError, match="network must be a boolean"):
        Permissions.from_manifest({"network": "yes"})


def test_bad_filesystem_type_rejected() -> None:
    with pytest.raises(ValueError, match="filesystem must be a string"):
        Permissions.from_manifest({"filesystem": 5})


def test_unknown_filesystem_value_rejected() -> None:
    with pytest.raises(ValueError, match="unknown filesystem permission"):
        Permissions.from_manifest({"filesystem": "delete"})


def test_none_with_scope_rejected() -> None:
    with pytest.raises(ValueError, match="does not take a scope"):
        Permissions.from_manifest({"filesystem": "none:/tmp"})
