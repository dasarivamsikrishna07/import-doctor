"""Licence verification: it must accept what the vendor signed and nothing else.

A licensing fault must never stop someone opening their own data, so every failure path resolves
to the Free baseline rather than raising.
"""

from __future__ import annotations

import base64
import json
import time
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from importdoctor.domain.models.license import Edition, LicenseType
from importdoctor.infrastructure.licensing.validator import (
    GRACE_DAYS,
    canonical_payload,
    days_remaining,
    load_license_file,
    verify_key_text,
)

DAY = 86_400


@pytest.fixture
def signing() -> tuple[Ed25519PrivateKey, dict[str, str]]:
    private = Ed25519PrivateKey.generate()
    from cryptography.hazmat.primitives import serialization

    raw = private.public_key().public_bytes(
        encoding=serialization.Encoding.Raw, format=serialization.PublicFormat.Raw
    )
    return private, {"k1": base64.b64encode(raw).decode()}


def _key(private: Ed25519PrivateKey, **overrides: object) -> str:
    payload: dict[str, object] = {
        "edition": "pro",
        "type": "perpetual",
        "customer": "Acme Ltd",
        "issued_at": 1,
        "trial_expires_at": None,
        "features": [],
    }
    payload.update(overrides)
    envelope = {
        "payload": payload,
        "signature": "ed25519:"
        + base64.b64encode(private.sign(canonical_payload(payload))).decode(),
        "key_id": "k1",
    }
    return base64.b64encode(json.dumps(envelope, sort_keys=True).encode()).decode()


def test_a_genuine_perpetual_licence_is_accepted(
    signing: tuple[Ed25519PrivateKey, dict[str, str]],
) -> None:
    private, keys = signing
    check = verify_key_text(_key(private), public_keys=keys)
    assert check.accepted is True
    assert check.license.edition is Edition.PRO
    assert check.license.customer == "Acme Ltd"


def test_enterprise_outranks_pro(signing: tuple[Ed25519PrivateKey, dict[str, str]]) -> None:
    private, keys = signing
    check = verify_key_text(_key(private, edition="enterprise"), public_keys=keys)
    assert check.license.allows(Edition.PRO) is True


def test_an_edited_payload_is_refused(signing: tuple[Ed25519PrivateKey, dict[str, str]]) -> None:
    """The whole point: upgrading yourself by editing the key must not work."""
    private, keys = signing
    genuine = base64.b64decode(_key(private))
    envelope = json.loads(genuine)
    envelope["payload"]["edition"] = "enterprise"  # tamper, keep the old signature
    forged = base64.b64encode(json.dumps(envelope, sort_keys=True).encode()).decode()

    check = verify_key_text(forged, public_keys=keys)
    assert check.accepted is False
    assert check.license.edition is Edition.FREE
    assert "altered" in check.reason


def test_a_licence_signed_by_someone_else_is_refused(
    signing: tuple[Ed25519PrivateKey, dict[str, str]],
) -> None:
    _, keys = signing
    impostor = Ed25519PrivateKey.generate()
    check = verify_key_text(_key(impostor), public_keys=keys)
    assert check.accepted is False
    assert check.license.edition is Edition.FREE


def test_an_unknown_key_id_is_refused(signing: tuple[Ed25519PrivateKey, dict[str, str]]) -> None:
    private, _ = signing
    check = verify_key_text(_key(private), public_keys={"other": "AAAA"})
    assert check.accepted is False


def test_a_live_trial_is_accepted_and_reports_days_left(
    signing: tuple[Ed25519PrivateKey, dict[str, str]],
) -> None:
    private, keys = signing
    now = time.time()
    key = _key(private, type="trial", trial_expires_at=now + 14 * DAY)
    check = verify_key_text(key, public_keys=keys, now=now)
    assert check.accepted is True
    assert check.license.license_type is LicenseType.TRIAL
    assert days_remaining(check.license, now=now) == 14


def test_an_expired_trial_falls_back_to_free(
    signing: tuple[Ed25519PrivateKey, dict[str, str]],
) -> None:
    private, keys = signing
    now = time.time()
    key = _key(private, type="trial", trial_expires_at=now - (GRACE_DAYS + 1) * DAY)
    check = verify_key_text(key, public_keys=keys, now=now)
    assert check.accepted is False
    assert check.license.edition is Edition.FREE
    assert "ended" in check.reason


def test_the_grace_period_covers_a_slightly_slow_clock(
    signing: tuple[Ed25519PrivateKey, dict[str, str]],
) -> None:
    private, keys = signing
    now = time.time()
    key = _key(private, type="trial", trial_expires_at=now - 1 * DAY)
    assert verify_key_text(key, public_keys=keys, now=now).accepted is True


def test_a_trial_without_an_expiry_is_refused(
    signing: tuple[Ed25519PrivateKey, dict[str, str]],
) -> None:
    private, keys = signing
    check = verify_key_text(_key(private, type="trial"), public_keys=keys)
    assert check.accepted is False


@pytest.mark.parametrize(
    "text", ["", "   ", "not a licence", "{", "e30=", "!!!!", '{"payload": 1}']
)
def test_rubbish_never_raises_and_lands_on_free(
    text: str, signing: tuple[Ed25519PrivateKey, dict[str, str]]
) -> None:
    _, keys = signing
    check = verify_key_text(text, public_keys=keys)
    assert check.accepted is False
    assert check.license.edition is Edition.FREE


def test_a_missing_licence_file_is_simply_free(tmp_path: Path) -> None:
    check = load_license_file(tmp_path / "nope.lic")
    assert check.accepted is False
    assert check.license.edition is Edition.FREE
    assert check.reason == ""  # absence is not an error worth reporting


def test_raw_json_is_accepted_as_well_as_the_pasted_key(
    signing: tuple[Ed25519PrivateKey, dict[str, str]], tmp_path: Path
) -> None:
    private, keys = signing
    envelope = base64.b64decode(_key(private)).decode()
    path = tmp_path / "licence.lic"
    path.write_text(envelope, encoding="utf-8")
    assert verify_key_text(envelope, public_keys=keys).accepted is True


def test_no_public_keys_shipped_means_no_licence_is_accepted(
    signing: tuple[Ed25519PrivateKey, dict[str, str]],
) -> None:
    """Pre-release state: with no signing key generated, everything is Free."""
    private, _ = signing
    assert verify_key_text(_key(private), public_keys={}).accepted is False
