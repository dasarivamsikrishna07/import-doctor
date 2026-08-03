"""SDK and API versioning + SemVer compatibility (plugin SDK §3).

``SDK_VERSION`` is the full SemVer of the SDK; ``API_VERSION`` is its ``MAJOR.MINOR`` — the
contract a plugin targets in ``plugin.toml``'s ``api_version``. Compatibility is decided on
``MAJOR.MINOR`` (PATCH ignored): a plugin built for ``1.2`` runs on host ``1.MINOR>=2`` within
the same MAJOR. Pure stdlib; safe to import from anywhere.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

SDK_VERSION = "1.0.0"
"""Full SemVer of the Import Doctor SDK."""

_VERSION_RE = re.compile(r"^(\d+)\.(\d+)(?:\.(\d+))?$")


@dataclass(frozen=True, slots=True)
class Version:
    """A parsed ``MAJOR.MINOR[.PATCH]`` version."""

    major: int
    minor: int
    patch: int = 0

    def __str__(self) -> str:
        return f"{self.major}.{self.minor}.{self.patch}"

    @property
    def api(self) -> str:
        """The ``MAJOR.MINOR`` contract string."""
        return f"{self.major}.{self.minor}"


def parse(version: str) -> Version:
    """Parse ``MAJOR.MINOR`` or ``MAJOR.MINOR.PATCH`` into a :class:`Version`.

    Raises:
        ValueError: If ``version`` is not a valid version string.
    """
    match = _VERSION_RE.match(version.strip())
    if match is None:
        raise ValueError(f"invalid version string: {version!r}")
    major, minor, patch = match.groups()
    return Version(int(major), int(minor), int(patch) if patch is not None else 0)


API_VERSION = parse(SDK_VERSION).api
"""The host's contract version (``MAJOR.MINOR`` of :data:`SDK_VERSION`)."""


def compatible(plugin_api_version: str, host_api_version: str = API_VERSION) -> bool:
    """True if a plugin targeting ``plugin_api_version`` runs on the given host API version.

    Compatible iff same MAJOR and ``host.MINOR >= plugin.MINOR`` (PATCH ignored). Invalid
    version strings are treated as incompatible rather than raising.
    """
    try:
        plugin = parse(plugin_api_version)
        host = parse(host_api_version)
    except ValueError:
        return False
    return plugin.major == host.major and host.minor >= plugin.minor
