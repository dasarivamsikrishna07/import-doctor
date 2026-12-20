"""Offline licence verification (``docs/08-delivery/03-licensing.md`` §4-§5).

A licence is a signed envelope: a JSON payload plus an Ed25519 signature over the *canonical*
payload bytes. Public keys are embedded in the binary and selected by ``key_id`` so a signing key
can be rotated without breaking licences already issued.

There is no server and no network call. Verification is arithmetic on bytes the customer already
has, which is what lets the product keep its offline guarantee while still being sold.

Nothing here raises. Any problem — missing file, corrupt JSON, unknown key, bad signature, expired
trial — resolves to the Free baseline, because a licensing fault must never stop someone opening
their own data.
"""

from __future__ import annotations

import base64
import binascii
import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from importdoctor.domain.models.license import (
    FREE_LICENSE,
    Edition,
    License,
    LicenseType,
)

#: Verification keys by ``key_id``, base64 raw Ed25519 public keys (32 bytes each).
#:
#: Ship the *public* half only; the private key is a release secret and never enters the
#: repository. Several may be listed at once so a rotated key keeps older licences working.
#: Empty until a signing key is generated with ``tools/issue_license.py --new-key``.
PUBLIC_KEYS: Final[dict[str, str]] = {}

#: Days a trial stays valid past its stated expiry, covering a customer whose clock is behind.
GRACE_DAYS: Final = 3
_SECONDS_PER_DAY: Final = 86_400


@dataclass(frozen=True, slots=True)
class LicenseCheck:
    """The outcome of verifying a licence, including why it was refused."""

    license: License
    accepted: bool
    reason: str = ""

    @property
    def is_free(self) -> bool:
        return self.license.edition is Edition.FREE


def canonical_payload(payload: dict[str, object]) -> bytes:
    """The exact bytes a signature covers.

    Sorted keys and no incidental whitespace, so signing and verifying agree byte for byte
    regardless of how either side serialised the document.
    """
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(
        "utf-8"
    )


def verify_key_text(
    text: str,
    *,
    public_keys: dict[str, str] | None = None,
    now: float | None = None,
) -> LicenseCheck:
    """Verify a pasted licence key or the contents of a ``.lic`` file."""
    keys = PUBLIC_KEYS if public_keys is None else public_keys
    moment = time.time() if now is None else now

    envelope = _decode_envelope(text)
    if envelope is None:
        return LicenseCheck(FREE_LICENSE, False, "This licence key is not readable.")

    payload = envelope.get("payload")
    signature_field = envelope.get("signature")
    key_id = str(envelope.get("key_id") or "")
    if not isinstance(payload, dict) or not isinstance(signature_field, str):
        return LicenseCheck(FREE_LICENSE, False, "This licence key is incomplete.")

    encoded = keys.get(key_id)
    if encoded is None:
        # Also covers the pre-release state where no signing key exists yet.
        return LicenseCheck(
            FREE_LICENSE, False, "This licence was issued for a different version of the product."
        )

    if not _signature_valid(encoded, signature_field, canonical_payload(payload)):
        return LicenseCheck(
            FREE_LICENSE, False, "This licence key has been altered and cannot be used."
        )

    return _license_from_payload(payload, key_id, moment)


def load_license_file(path: str | Path, *, now: float | None = None) -> LicenseCheck:
    """Verify the licence stored at ``path``; Free when it is absent or unreadable."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return LicenseCheck(FREE_LICENSE, False, "")
    return verify_key_text(text, now=now)


def _decode_envelope(text: str) -> dict[str, object] | None:
    """Accept either raw JSON or the base64 key string customers paste."""
    stripped = "".join(text.split())
    if not stripped:
        return None
    if stripped.startswith("{"):
        return _json_object(text)
    try:
        decoded = base64.b64decode(stripped, validate=True)
    except (binascii.Error, ValueError):
        return None
    try:
        return _json_object(decoded.decode("utf-8"))
    except UnicodeDecodeError:
        return None


def _json_object(text: str) -> dict[str, object] | None:
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None


def _signature_valid(public_key_b64: str, signature_b64: str, signed: bytes) -> bool:
    raw_signature = signature_b64.split(":", 1)[-1]  # tolerate the "ed25519:" prefix
    try:
        key = Ed25519PublicKey.from_public_bytes(base64.b64decode(public_key_b64, validate=True))
        key.verify(base64.b64decode(raw_signature, validate=True), signed)
    except (InvalidSignature, binascii.Error, ValueError):
        return False
    return True


def _license_from_payload(payload: dict[str, object], key_id: str, now: float) -> LicenseCheck:
    try:
        edition = Edition(str(payload.get("edition", "free")))
        license_type = LicenseType(str(payload.get("type", "perpetual")))
    except ValueError:
        return LicenseCheck(FREE_LICENSE, False, "This licence names a tier this version knows.")

    expires = payload.get("trial_expires_at")
    expires_at = float(expires) if isinstance(expires, (int, float)) else None

    if license_type is LicenseType.TRIAL:
        if expires_at is None:
            return LicenseCheck(FREE_LICENSE, False, "This trial licence has no expiry date.")
        if now > expires_at + GRACE_DAYS * _SECONDS_PER_DAY:
            return LicenseCheck(FREE_LICENSE, False, "This trial has ended.")

    features = payload.get("features")
    return LicenseCheck(
        License(
            edition=edition,
            license_type=license_type,
            trial_expires_at=expires_at,
            customer=str(payload.get("customer", "")),
            features=(
                frozenset(str(f) for f in features) if isinstance(features, list) else frozenset()
            ),
            key_id=key_id,
        ),
        True,
    )


def days_remaining(license_: License, *, now: float | None = None) -> int | None:
    """Whole days left on a trial, or ``None`` for a perpetual licence."""
    if license_.license_type is not LicenseType.TRIAL or license_.trial_expires_at is None:
        return None
    moment = time.time() if now is None else now
    return max(0, int((license_.trial_expires_at - moment) // _SECONDS_PER_DAY))
