"""Declared plugin capabilities (plugin SDK §7.3). Defaults deny.

The manifest only *declares* intent; enforcement and the trust-prompt flow live in the plugin
loader / security layer. Network is denied by default (offline guarantee); filesystem access
defaults to ``NONE``. Pure stdlib.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum


class FilesystemAccess(Enum):
    """Declared filesystem capability, from least to most privileged."""

    NONE = "none"
    SELECTED = "selected"  # only files the user explicitly picks
    READ = "read"  # broader read scope (requires a trust prompt)
    WRITE = "write"  # broader write scope (requires a trust prompt)


@dataclass(frozen=True, slots=True)
class Permissions:
    """A plugin's declared capabilities. Construct via :meth:`from_manifest` (defaults deny)."""

    network: bool = False
    filesystem: FilesystemAccess = FilesystemAccess.NONE
    filesystem_scope: str | None = None

    @property
    def requires_trust_prompt(self) -> bool:
        """True if the declaration exceeds the always-allowed baseline (net or broad fs)."""
        return self.network or self.filesystem in (FilesystemAccess.READ, FilesystemAccess.WRITE)

    @classmethod
    def from_manifest(cls, table: Mapping[str, object] | None) -> Permissions:
        """Build permissions from a ``[permissions]`` table; missing keys default to deny.

        Accepts ``filesystem`` as ``"none"``/``"selected"``/``"read:<scope>"``/``"write:<scope>"``.

        Raises:
            ValueError: On an unrecognized value type or filesystem token.
        """
        if table is None:
            return cls()
        network = table.get("network", False)
        if not isinstance(network, bool):
            raise ValueError("permissions.network must be a boolean")
        fs_raw = table.get("filesystem", "none")
        if not isinstance(fs_raw, str):
            raise ValueError("permissions.filesystem must be a string")
        access, scope = _parse_filesystem(fs_raw)
        return cls(network=network, filesystem=access, filesystem_scope=scope)


def _parse_filesystem(value: str) -> tuple[FilesystemAccess, str | None]:
    kind, _, raw_scope = value.partition(":")
    scope = raw_scope or None
    try:
        access = FilesystemAccess(kind)
    except ValueError:
        raise ValueError(f"unknown filesystem permission: {value!r}") from None
    if access in (FilesystemAccess.NONE, FilesystemAccess.SELECTED) and scope is not None:
        raise ValueError(f"filesystem '{access.value}' does not take a scope")
    return access, scope
