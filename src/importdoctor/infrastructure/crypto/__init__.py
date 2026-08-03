"""Local cryptographic verification (Ed25519) for licensing and auto-update.

Verification only — the app never holds a private key. Signatures are always over a *canonical*
JSON payload so they are deterministic and tamper-evident. See
``docs/08-delivery/02-auto-update.md`` §5 and ``docs/08-delivery/03-licensing.md`` §4.
"""

from importdoctor.infrastructure.crypto.signing import (
    canonical_payload_bytes,
    generate_keypair,
    sign_bytes,
    sign_payload,
    verify_bytes,
    verify_payload,
)

__all__ = [
    "canonical_payload_bytes",
    "generate_keypair",
    "sign_bytes",
    "sign_payload",
    "verify_bytes",
    "verify_payload",
]
