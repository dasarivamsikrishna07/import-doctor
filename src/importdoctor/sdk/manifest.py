"""``plugin.toml`` parsing and validation (plugin SDK §7).

The manifest is the declarative contract the host validates before loading a plugin: identity,
targeted ``api_version``, contributed entry points, and declared permissions. Parsing uses the
stdlib ``tomllib``; no network, no code execution. See ``docs/04-plugins/02-plugin-sdk.md`` §7.
"""

from __future__ import annotations

import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import cast

from importdoctor.constants import (
    ENTRY_POINT_EXPORTERS,
    ENTRY_POINT_FIXERS,
    ENTRY_POINT_PARSERS,
    ENTRY_POINT_RULES,
    ENTRY_POINT_SCHEMAS,
)
from importdoctor.domain.errors import PluginError
from importdoctor.sdk.permissions import Permissions

_REQUIRED_FIELDS = ("id", "name", "version", "api_version", "author", "description")

# Maps a manifest [entrypoints] table key to its locked entry-point group.
_ENTRYPOINT_GROUPS = {
    "rules": ENTRY_POINT_RULES,
    "fixers": ENTRY_POINT_FIXERS,
    "parsers": ENTRY_POINT_PARSERS,
    "exporters": ENTRY_POINT_EXPORTERS,
    "schemas": ENTRY_POINT_SCHEMAS,
}


@dataclass(frozen=True, slots=True)
class EntryPointRef:
    """One contributed component: its declared name, its ``module:object`` path, and its group."""

    name: str
    object_path: str
    group: str


@dataclass(frozen=True, slots=True)
class PluginManifest:
    """A validated ``plugin.toml``."""

    id: str
    name: str
    version: str
    api_version: str
    author: str
    description: str
    permissions: Permissions
    entrypoints: tuple[EntryPointRef, ...] = ()
    homepage: str | None = None
    license: str | None = None
    extra: Mapping[str, object] = field(default_factory=dict)


def parse_manifest(text: str) -> PluginManifest:
    """Parse and validate manifest ``text`` (TOML) into a :class:`PluginManifest`.

    Raises:
        PluginError: On invalid TOML, a missing/blank required field, or a bad entry-point table.
    """
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise PluginError("plugin.toml is not valid TOML.", detail=str(exc)) from exc
    return _from_mapping(data)


def load_manifest(path: str | Path) -> PluginManifest:
    """Read and validate a ``plugin.toml`` file.

    Raises:
        PluginError: If the file cannot be read or fails validation.
    """
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError as exc:
        raise PluginError(f"Could not read plugin manifest: {path}", detail=str(exc)) from exc
    return parse_manifest(text)


def _from_mapping(data: Mapping[str, object]) -> PluginManifest:
    for required in _REQUIRED_FIELDS:
        value = data.get(required)
        if not isinstance(value, str) or not value.strip():
            raise PluginError(f"plugin.toml is missing required field '{required}'.")
    permissions = _permissions(data.get("permissions"))
    entrypoints = _entrypoints(data.get("entrypoints"))
    return PluginManifest(
        id=_str(data, "id"),
        name=_str(data, "name"),
        version=_str(data, "version"),
        api_version=_str(data, "api_version"),
        author=_str(data, "author"),
        description=_str(data, "description"),
        permissions=permissions,
        entrypoints=entrypoints,
        homepage=_optional_str(data.get("homepage")),
        license=_optional_str(data.get("license")),
    )


def _permissions(raw: object) -> Permissions:
    if raw is not None and not isinstance(raw, Mapping):
        raise PluginError("plugin.toml [permissions] must be a table.")
    try:
        return Permissions.from_manifest(raw)
    except ValueError as exc:
        raise PluginError(f"Invalid plugin permissions: {exc}") from exc


def _entrypoints(raw: object) -> tuple[EntryPointRef, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, Mapping):
        raise PluginError("plugin.toml [entrypoints] must be a table.")
    refs: list[EntryPointRef] = []
    for key, entries in raw.items():
        group = _ENTRYPOINT_GROUPS.get(key)
        if group is None:
            raise PluginError(f"Unknown entrypoint group '{key}' in plugin.toml.")
        if not isinstance(entries, Sequence) or isinstance(entries, (str, bytes)):
            raise PluginError(f"entrypoints.{key} must be an array of tables.")
        for entry in entries:
            if not isinstance(entry, Mapping):
                raise PluginError(f"Each entrypoints.{key} item must be a table.")
            name = entry.get("name")
            obj = entry.get("object")
            if not isinstance(name, str) or not isinstance(obj, str):
                raise PluginError(f"entrypoints.{key} needs string 'name' and 'object'.")
            refs.append(EntryPointRef(name=name, object_path=obj, group=group))
    return tuple(refs)


def _str(data: Mapping[str, object], key: str) -> str:
    # Callers only reach this after the _REQUIRED_FIELDS type/blank check above.
    return cast("str", data[key])


def _optional_str(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise PluginError("expected a string value in plugin.toml")
    return value
