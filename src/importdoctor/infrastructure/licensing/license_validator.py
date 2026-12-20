"""``LicenseValidator``: verify a signed ``.lic`` envelope entirely offline.

Verifies the Ed25519 signature over the canonical payload, then resolves the effective license —
a trial past its expiry (plus grace) degrades to Free, and any tamper/parse failure degrades to
Free (never locks the user out). No network, ever. ``now`` is injected for deterministic tests.
See ``docs/08-delivery/03-licensing.md`` §4/§5/§10.
"""

from __future__ import annotations

import json
from collections.abc import Mapping

from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

from importdoctor.domain.models.license import (
    FREE_LICENSE,
    Edition,
    License,
    LicenseType,
)
from importdoctor.infrastructure.crypto.signing import sign_payload, verify_payload


class LicenseValidator:
    """Validates signed license envelopes against a bundled public key.

    Args:
        public_key: The vendor's Ed25519 public key (bundled with the app).
        grace_seconds: Extra time granted past a trial's expiry before degrading to Free.
    """

    def __init__(self, public_key: Ed25519PublicKey, *, grace_seconds: float = 0.0) -> None:
        self._public_key = public_key
        self._grace = grace_seconds

    def validate(self, envelope: str | bytes, *, now: float) -> License:
        """Resolve a license envelope to an effective :class:`License`.

        Any failure (bad JSON, missing fields, bad signature, expired trial) resolves to
        :data:`FREE_LICENSE` — the app is always usable. ``now`` is a POSIX timestamp.
        """
        payload = self._verified_payload(envelope)
        if payload is None:
            return FREE_LICENSE
        try:
            edition = Edition(payload["edition"])
            license_type = LicenseType(payload["type"])
        except (KeyError, ValueError):
            return FREE_LICENSE

        trial_expires_at = payload.get("trial_expires_at")
        if license_type is LicenseType.TRIAL:
            if not isinstance(trial_expires_at, (int, float)):
                return FREE_LICENSE
            if now > float(trial_expires_at) + self._grace:
                return FREE_LICENSE  # expired trial degrades to Free (no lockout)

        features = payload.get("features", [])
        feature_set = (
            frozenset(str(f) for f in features) if isinstance(features, list) else frozenset()
        )
        return License(
            edition=edition,
            license_type=license_type,
            trial_expires_at=(
                float(trial_expires_at) if isinstance(trial_expires_at, (int, float)) else None
            ),
            customer=str(payload.get("customer", "")),
            features=feature_set,
            key_id=str(payload.get("key_id", "")),
        )

    def _verified_payload(self, envelope: str | bytes) -> Mapping[str, object] | None:
        try:
            data = json.loads(envelope)
        except (json.JSONDecodeError, TypeError, ValueError):
            return None
        if not isinstance(data, dict):
            return None
        payload = data.get("payload")
        signature = data.get("signature")
        if not isinstance(payload, dict) or not isinstance(signature, str):
            return None
        if not verify_payload(payload, signature, self._public_key):
            return None
        return payload


def encode_license(payload: Mapping[str, object], private_key: Ed25519PrivateKey) -> str:
    """Build a signed license envelope JSON string (test/vendor tooling only)."""
    return json.dumps({"payload": dict(payload), "signature": sign_payload(payload, private_key)})
