"""Tests for Ed25519 canonical-payload and detached-bytes signing/verification."""

from __future__ import annotations

from importdoctor.infrastructure.crypto.signing import (
    canonical_payload_bytes,
    generate_keypair,
    sign_bytes,
    sign_payload,
    verify_bytes,
    verify_payload,
)


def test_canonical_bytes_are_order_independent() -> None:
    a = canonical_payload_bytes({"b": 1, "a": 2})
    b = canonical_payload_bytes({"a": 2, "b": 1})
    assert a == b


def test_payload_roundtrip_verifies() -> None:
    priv, pub = generate_keypair()
    payload = {"edition": "pro", "type": "perpetual"}
    sig = sign_payload(payload, priv)
    assert verify_payload(payload, sig, pub) is True


def test_payload_tamper_fails() -> None:
    priv, pub = generate_keypair()
    payload = {"edition": "pro"}
    sig = sign_payload(payload, priv)
    assert verify_payload({"edition": "enterprise"}, sig, pub) is False


def test_payload_wrong_key_fails() -> None:
    priv, _ = generate_keypair()
    _, other_pub = generate_keypair()
    payload = {"x": 1}
    assert verify_payload(payload, sign_payload(payload, priv), other_pub) is False


def test_bad_signature_strings_are_rejected() -> None:
    _, pub = generate_keypair()
    assert verify_payload({"x": 1}, "not-prefixed", pub) is False
    assert verify_payload({"x": 1}, "ed25519:!!!notbase64!!!", pub) is False


def test_detached_bytes_roundtrip() -> None:
    priv, pub = generate_keypair()
    data = b"manifest contents"
    sig = sign_bytes(data, priv)
    assert verify_bytes(data, sig, pub) is True
    assert verify_bytes(b"tampered", sig, pub) is False
    assert verify_bytes(data, "nope", pub) is False
    assert verify_bytes(data, "ed25519:!!!notbase64!!!", pub) is False


def test_load_public_key_raw_and_pem() -> None:
    from cryptography.hazmat.primitives import serialization

    from importdoctor.infrastructure.crypto.signing import load_public_key

    priv, pub = generate_keypair()
    raw = pub.public_bytes(
        encoding=serialization.Encoding.Raw, format=serialization.PublicFormat.Raw
    )
    loaded_raw = load_public_key(raw)
    pem = pub.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    loaded_pem = load_public_key(pem)
    # Both loaded keys verify a signature made by the matching private key.
    sig = sign_bytes(b"data", priv)
    assert verify_bytes(b"data", sig, loaded_raw) is True
    assert verify_bytes(b"data", sig, loaded_pem) is True
