"""Ed25519 signing/verification over canonical JSON payloads.

The app ships only the **public** key and verifies; ``sign_payload``/``generate_keypair`` exist for
tests and the vendor's offline signing tooling (production private keys are release secrets, never
in the repo — delivery decision #6). The signed bytes are the canonicalized payload (sorted keys,
compact separators, UTF-8) so signatures are deterministic (ADR-001).
"""

from __future__ import annotations

import base64
import json
from collections.abc import Mapping

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

_SIG_PREFIX = "ed25519:"


def canonical_payload_bytes(payload: Mapping[str, object]) -> bytes:
    """Return the deterministic UTF-8 bytes signed/verified for ``payload``."""
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(
        "utf-8"
    )


def sign_payload(payload: Mapping[str, object], private_key: Ed25519PrivateKey) -> str:
    """Sign a payload; return a ``"ed25519:<base64>"`` signature string (test/vendor tooling)."""
    signature = private_key.sign(canonical_payload_bytes(payload))
    return _SIG_PREFIX + base64.b64encode(signature).decode("ascii")


def verify_payload(
    payload: Mapping[str, object],
    signature: str,
    public_key: Ed25519PublicKey,
) -> bool:
    """Verify a ``"ed25519:<base64>"`` signature over ``payload``. Never raises.

    Returns False on a bad prefix, malformed base64, or signature mismatch — a tampered or
    corrupt document simply fails verification.
    """
    if not signature.startswith(_SIG_PREFIX):
        return False
    try:
        raw = base64.b64decode(signature[len(_SIG_PREFIX) :], validate=True)
    except (ValueError, TypeError):
        return False
    try:
        public_key.verify(raw, canonical_payload_bytes(payload))
    except InvalidSignature:
        return False
    return True


def sign_bytes(data: bytes, private_key: Ed25519PrivateKey) -> str:
    """Sign raw bytes (detached); return ``"ed25519:<base64>"`` (test/vendor tooling)."""
    return _SIG_PREFIX + base64.b64encode(private_key.sign(data)).decode("ascii")


def verify_bytes(data: bytes, signature: str, public_key: Ed25519PublicKey) -> bool:
    """Verify a detached ``"ed25519:<base64>"`` signature over raw ``data``. Never raises."""
    if not signature.startswith(_SIG_PREFIX):
        return False
    try:
        raw = base64.b64decode(signature[len(_SIG_PREFIX) :], validate=True)
    except (ValueError, TypeError):
        return False
    try:
        public_key.verify(raw, data)
    except InvalidSignature:
        return False
    return True


def load_public_key(pem_or_raw: bytes) -> Ed25519PublicKey:
    """Load an Ed25519 public key from raw 32 bytes (or PEM, best-effort)."""
    if len(pem_or_raw) == 32:
        return Ed25519PublicKey.from_public_bytes(pem_or_raw)
    from cryptography.hazmat.primitives.serialization import load_pem_public_key

    key = load_pem_public_key(pem_or_raw)
    if not isinstance(key, Ed25519PublicKey):  # pragma: no cover - defensive
        raise ValueError("not an Ed25519 public key")
    return key


def generate_keypair() -> tuple[Ed25519PrivateKey, Ed25519PublicKey]:
    """Generate a fresh Ed25519 keypair (test/vendor tooling; never at app runtime)."""
    private_key = Ed25519PrivateKey.generate()
    return private_key, private_key.public_key()
