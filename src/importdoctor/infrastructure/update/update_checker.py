"""``UpdateChecker``: verify a signed static manifest and report a newer release.

Verifies the detached Ed25519 signature over the raw manifest bytes **before** trusting anything,
then compares versions. The version check is the only optional network feature — it is skipped
entirely when disabled, and the network ``fetch`` is injected (no network in tests). It sends no
user data. Downloaded payloads are never executed here; applying is a separate staged step. See
``docs/08-delivery/02-auto-update.md`` §4/§5.
"""

from __future__ import annotations

import json
from collections.abc import Callable

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from importdoctor.domain.errors import ImportDoctorError
from importdoctor.domain.models.update import UpdateArtifact, UpdateInfo
from importdoctor.infrastructure.crypto.signing import verify_bytes
from importdoctor.sdk.version import parse

# fetch(url) -> bytes; injected so the checker is offline in tests and the app controls networking.
Fetch = Callable[[str], bytes]


def is_newer(candidate: str, current: str) -> bool:
    """True if ``candidate`` is a strictly newer semantic version than ``current``.

    Invalid version strings compare as not-newer (never surface a bogus update).
    """
    try:
        c, cur = parse(candidate), parse(current)
    except ValueError:
        return False
    return (c.major, c.minor, c.patch) > (cur.major, cur.minor, cur.patch)


class UpdateChecker:
    """Fetches and verifies a channel's signed manifest and reports available updates."""

    def __init__(
        self,
        public_key: Ed25519PublicKey,
        manifest_url: str,
        *,
        fetch: Fetch | None = None,
        enabled: bool = True,
    ) -> None:
        self._public_key = public_key
        self._manifest_url = manifest_url
        self._fetch = fetch
        self._enabled = enabled

    def check(self, current_version: str) -> UpdateInfo | None:
        """Return a newer :class:`UpdateInfo`, or ``None`` if up-to-date/disabled/unverified.

        Never raises for network/verify problems — a failed or disabled check is simply "no
        update" so the app is unaffected.
        """
        if not self._enabled or self._fetch is None:
            return None
        try:
            manifest_bytes = self._fetch(self._manifest_url)
            signature = self._fetch(self._manifest_url + ".sig").decode("ascii").strip()
        except (OSError, ImportDoctorError, UnicodeDecodeError):
            return None
        if not verify_bytes(manifest_bytes, signature, self._public_key):
            return None  # verify before trust
        info = self._parse(manifest_bytes)
        if info is None or not is_newer(info.version, current_version):
            return None
        return info

    @staticmethod
    def _parse(manifest_bytes: bytes) -> UpdateInfo | None:
        try:
            data = json.loads(manifest_bytes)
        except (json.JSONDecodeError, ValueError):
            return None
        if not isinstance(data, dict):
            return None
        version = data.get("version")
        channel = data.get("channel")
        if not isinstance(version, str) or not isinstance(channel, str):
            return None
        artifacts_raw = data.get("artifacts", {})
        artifacts: list[UpdateArtifact] = []
        if isinstance(artifacts_raw, dict):
            for platform, spec in artifacts_raw.items():
                if isinstance(spec, dict) and "url" in spec and "sha256" in spec:
                    artifacts.append(
                        UpdateArtifact(
                            platform=str(platform),
                            url=str(spec["url"]),
                            sha256=str(spec["sha256"]),
                        )
                    )
        return UpdateInfo(
            version=version,
            channel=channel,
            notes=str(data.get("notes", "")),
            artifacts=tuple(artifacts),
        )
