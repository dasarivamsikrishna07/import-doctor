"""Tests for offline license validation (Ed25519), trial expiry, and tamper handling."""

from __future__ import annotations

from importdoctor.domain.models.license import Edition, LicenseType
from importdoctor.infrastructure.crypto.signing import generate_keypair
from importdoctor.infrastructure.licensing.license_validator import (
    LicenseValidator,
    encode_license,
)


def test_valid_perpetual_pro_license() -> None:
    priv, pub = generate_keypair()
    envelope = encode_license(
        {"edition": "pro", "type": "perpetual", "customer": "Acme", "key_id": "k1"}, priv
    )
    lic = LicenseValidator(pub).validate(envelope, now=1000.0)
    assert lic.edition is Edition.PRO
    assert lic.license_type is LicenseType.PERPETUAL
    assert lic.customer == "Acme"
    assert lic.allows(Edition.PRO) and not lic.allows(Edition.ENTERPRISE)


def test_enterprise_with_features() -> None:
    priv, pub = generate_keypair()
    envelope = encode_license(
        {"edition": "enterprise", "type": "perpetual", "features": ["sso", "audit"]}, priv
    )
    lic = LicenseValidator(pub).validate(envelope, now=0.0)
    assert lic.edition is Edition.ENTERPRISE
    assert lic.has_feature("sso") and lic.has_feature("audit")


def test_active_trial_grants_edition() -> None:
    priv, pub = generate_keypair()
    envelope = encode_license({"edition": "pro", "type": "trial", "trial_expires_at": 2000.0}, priv)
    lic = LicenseValidator(pub).validate(envelope, now=1500.0)
    assert lic.edition is Edition.PRO
    assert lic.license_type is LicenseType.TRIAL


def test_expired_trial_degrades_to_free() -> None:
    priv, pub = generate_keypair()
    envelope = encode_license({"edition": "pro", "type": "trial", "trial_expires_at": 2000.0}, priv)
    lic = LicenseValidator(pub).validate(envelope, now=2001.0)
    assert lic.edition is Edition.FREE


def test_grace_period_extends_trial() -> None:
    priv, pub = generate_keypair()
    envelope = encode_license({"edition": "pro", "type": "trial", "trial_expires_at": 2000.0}, priv)
    lic = LicenseValidator(pub, grace_seconds=100.0).validate(envelope, now=2050.0)
    assert lic.edition is Edition.PRO


def test_tampered_license_degrades_to_free() -> None:
    priv, pub = generate_keypair()
    envelope = encode_license({"edition": "pro", "type": "perpetual"}, priv)
    tampered = envelope.replace('"pro"', '"enterprise"')
    assert LicenseValidator(pub).validate(tampered, now=0.0).edition is Edition.FREE


def test_wrong_key_degrades_to_free() -> None:
    priv, _ = generate_keypair()
    _, other_pub = generate_keypair()
    envelope = encode_license({"edition": "pro", "type": "perpetual"}, priv)
    assert LicenseValidator(other_pub).validate(envelope, now=0.0).edition is Edition.FREE


def test_malformed_envelope_degrades_to_free() -> None:
    _, pub = generate_keypair()
    validator = LicenseValidator(pub)
    assert validator.validate("{not json", now=0.0).edition is Edition.FREE
    assert validator.validate("[]", now=0.0).edition is Edition.FREE


def test_trial_without_expiry_degrades_to_free() -> None:
    priv, pub = generate_keypair()
    envelope = encode_license({"edition": "pro", "type": "trial"}, priv)
    assert LicenseValidator(pub).validate(envelope, now=0.0).edition is Edition.FREE


def test_unknown_edition_degrades_to_free() -> None:
    priv, pub = generate_keypair()
    envelope = encode_license({"edition": "ultra", "type": "perpetual"}, priv)
    assert LicenseValidator(pub).validate(envelope, now=0.0).edition is Edition.FREE


def test_non_dict_payload_degrades_to_free() -> None:
    _, pub = generate_keypair()
    # Well-formed JSON envelope but payload is not an object -> rejected.
    envelope = '{"payload": "not-an-object", "signature": "ed25519:AAAA"}'
    assert LicenseValidator(pub).validate(envelope, now=0.0).edition is Edition.FREE
