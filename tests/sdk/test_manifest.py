"""Tests for plugin.toml manifest parsing/validation."""

from __future__ import annotations

from pathlib import Path

import pytest

from importdoctor.constants import ENTRY_POINT_FIXERS, ENTRY_POINT_RULES
from importdoctor.domain.errors import PluginError
from importdoctor.sdk.manifest import load_manifest, parse_manifest
from importdoctor.sdk.permissions import FilesystemAccess

_FULL = """
id          = "com.acme.iban"
name        = "ACME IBAN Validator"
version     = "1.3.0"
api_version = "1.2"
author      = "ACME Data Tools"
description = "Validates IBANs."
homepage    = "https://example.com/iban"
license     = "MIT"

[entrypoints]
rules  = [{ name = "iban_format", object = "id_iban.rule:IbanFormatRule" }]
fixers = [{ name = "iban_format", object = "id_iban.fixer:IbanFixer" }]

[permissions]
network    = false
filesystem = "selected"
"""


def test_parse_full_manifest() -> None:
    manifest = parse_manifest(_FULL)
    assert manifest.id == "com.acme.iban"
    assert manifest.api_version == "1.2"
    assert manifest.license == "MIT"
    assert manifest.permissions.filesystem is FilesystemAccess.SELECTED
    assert len(manifest.entrypoints) == 2
    groups = {ref.group for ref in manifest.entrypoints}
    assert groups == {ENTRY_POINT_RULES, ENTRY_POINT_FIXERS}


def test_parse_minimal_manifest() -> None:
    manifest = parse_manifest(
        'id="a"\nname="A"\nversion="1.0.0"\napi_version="1.0"\nauthor="Me"\ndescription="d"\n'
    )
    assert manifest.entrypoints == ()
    assert manifest.permissions.network is False


def test_invalid_toml_raises() -> None:
    with pytest.raises(PluginError, match="not valid TOML"):
        parse_manifest("id = = =")


@pytest.mark.parametrize("field", ["id", "name", "version", "api_version", "author", "description"])
def test_missing_required_field_raises(field: str) -> None:
    lines = [
        'id="a"',
        'name="A"',
        'version="1.0.0"',
        'api_version="1.0"',
        'author="Me"',
        'description="d"',
    ]
    kept = [ln for ln in lines if not ln.startswith(field + "=")]
    with pytest.raises(PluginError, match=f"missing required field '{field}'"):
        parse_manifest("\n".join(kept))


def test_blank_required_field_raises() -> None:
    with pytest.raises(PluginError, match="missing required field 'name'"):
        parse_manifest(
            'id="a"\nname="  "\nversion="1"\napi_version="1.0"\nauthor="Me"\ndescription="d"\n'
        )


def test_unknown_entrypoint_group_raises() -> None:
    text = (
        'id="a"\nname="A"\nversion="1"\napi_version="1.0"\nauthor="Me"\ndescription="d"\n'
        '[entrypoints]\nwidgets = [{ name = "x", object = "m:C" }]\n'
    )
    with pytest.raises(PluginError, match="Unknown entrypoint group"):
        parse_manifest(text)


def test_entrypoint_missing_object_raises() -> None:
    text = (
        'id="a"\nname="A"\nversion="1"\napi_version="1.0"\nauthor="Me"\ndescription="d"\n'
        '[entrypoints]\nrules = [{ name = "x" }]\n'
    )
    with pytest.raises(PluginError, match="string 'name' and 'object'"):
        parse_manifest(text)


def test_bad_permissions_table_raises() -> None:
    text = (
        'id="a"\nname="A"\nversion="1"\napi_version="1.0"\nauthor="Me"\ndescription="d"\n'
        '[permissions]\nfilesystem = "delete"\n'
    )
    with pytest.raises(PluginError, match="Invalid plugin permissions"):
        parse_manifest(text)


_BASE = 'id="a"\nname="A"\nversion="1"\napi_version="1.0"\nauthor="Me"\ndescription="d"\n'


def test_permissions_not_a_table_raises() -> None:
    with pytest.raises(PluginError, match=r"\[permissions\] must be a table"):
        parse_manifest(_BASE + 'permissions = "nope"\n')


def test_entrypoints_not_a_table_raises() -> None:
    with pytest.raises(PluginError, match=r"\[entrypoints\] must be a table"):
        parse_manifest(_BASE + 'entrypoints = "nope"\n')


def test_entrypoints_group_not_array_raises() -> None:
    with pytest.raises(PluginError, match="must be an array of tables"):
        parse_manifest(_BASE + '[entrypoints]\nrules = "x"\n')


def test_entrypoints_item_not_table_raises() -> None:
    with pytest.raises(PluginError, match="item must be a table"):
        parse_manifest(_BASE + "[entrypoints]\nrules = [1, 2]\n")


def test_optional_field_wrong_type_raises() -> None:
    with pytest.raises(PluginError, match="expected a string value"):
        parse_manifest(_BASE + "homepage = 5\n")


def test_load_manifest_from_file(tmp_path: Path) -> None:
    path = tmp_path / "plugin.toml"
    path.write_text(_FULL, encoding="utf-8")
    assert load_manifest(path).id == "com.acme.iban"


def test_load_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(PluginError, match="Could not read plugin manifest"):
        load_manifest(tmp_path / "nope.toml")
