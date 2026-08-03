"""Auto-update value objects: a release's artifacts and the update-check result.

Pure domain data. The infrastructure ``UpdateChecker`` verifies a signed manifest and produces
an :class:`UpdateInfo`; the UI offers it to the user. See ``docs/08-delivery/02-auto-update.md`` §4.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class UpdateArtifact:
    """A downloadable installer for one platform, with its integrity hash."""

    platform: str
    url: str
    sha256: str


@dataclass(frozen=True, slots=True)
class UpdateInfo:
    """A newer release available on the user's channel."""

    version: str
    channel: str
    notes: str
    artifacts: tuple[UpdateArtifact, ...]

    def artifact_for(self, platform: str) -> UpdateArtifact | None:
        """The artifact for ``platform`` (e.g. ``"win-x64"``), if published."""
        for artifact in self.artifacts:
            if artifact.platform == platform:
                return artifact
        return None
