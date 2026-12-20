"""Tests for the signed update checker (verify-before-trust, offline-safe, version compare)."""

from __future__ import annotations

import json
from collections.abc import Callable

from importdoctor.infrastructure.crypto.signing import generate_keypair, sign_bytes
from importdoctor.infrastructure.update.update_checker import UpdateChecker, is_newer

_URL = "https://cdn.example.test/stable/manifest.json"


def _manifest(version: str = "1.2.0") -> bytes:
    return json.dumps(
        {
            "manifest_version": 1,
            "channel": "stable",
            "version": version,
            "notes": "bug fixes",
            "artifacts": {
                "win-x64": {"url": "https://x/setup.exe", "sha256": "9f2c"},
                "linux-x64": {"url": "https://x/app.AppImage", "sha256": "77de"},
            },
        }
    ).encode("utf-8")


def _fetch_factory(manifest: bytes, signature: str) -> Callable[[str], bytes]:
    def fetch(url: str) -> bytes:
        return signature.encode("ascii") if url.endswith(".sig") else manifest

    return fetch


def test_is_newer() -> None:
    assert is_newer("1.2.0", "1.1.9") is True
    assert is_newer("1.2.0", "1.2.0") is False
    assert is_newer("1.1.0", "1.2.0") is False
    assert is_newer("bad", "1.0.0") is False


def test_check_returns_update_when_newer() -> None:
    priv, pub = generate_keypair()
    manifest = _manifest("1.2.0")
    checker = UpdateChecker(pub, _URL, fetch=_fetch_factory(manifest, sign_bytes(manifest, priv)))
    info = checker.check("1.1.0")
    assert info is not None
    assert info.version == "1.2.0"
    artifact = info.artifact_for("win-x64")
    assert artifact is not None
    assert artifact.url == "https://x/setup.exe"
    assert info.artifact_for("macos") is None


def test_check_none_when_up_to_date() -> None:
    priv, pub = generate_keypair()
    manifest = _manifest("1.2.0")
    checker = UpdateChecker(pub, _URL, fetch=_fetch_factory(manifest, sign_bytes(manifest, priv)))
    assert checker.check("1.2.0") is None


def test_check_disabled_returns_none() -> None:
    priv, pub = generate_keypair()
    manifest = _manifest()
    checker = UpdateChecker(
        pub, _URL, fetch=_fetch_factory(manifest, sign_bytes(manifest, priv)), enabled=False
    )
    assert checker.check("1.0.0") is None


def test_check_no_fetch_returns_none() -> None:
    _, pub = generate_keypair()
    assert UpdateChecker(pub, _URL).check("1.0.0") is None


def test_bad_signature_rejected() -> None:
    priv, _ = generate_keypair()
    _, other_pub = generate_keypair()
    manifest = _manifest("2.0.0")
    checker = UpdateChecker(
        other_pub, _URL, fetch=_fetch_factory(manifest, sign_bytes(manifest, priv))
    )
    assert checker.check("1.0.0") is None  # signed by a different key -> not trusted


def test_fetch_failure_returns_none() -> None:
    _, pub = generate_keypair()

    def boom(url: str) -> bytes:
        raise OSError("network down")

    assert UpdateChecker(pub, _URL, fetch=boom).check("1.0.0") is None


def test_malformed_manifest_returns_none() -> None:
    priv, pub = generate_keypair()
    manifest = b"{not json"
    checker = UpdateChecker(pub, _URL, fetch=_fetch_factory(manifest, sign_bytes(manifest, priv)))
    assert checker.check("1.0.0") is None


def _signed_checker(manifest: bytes) -> UpdateChecker:
    priv, pub = generate_keypair()
    return UpdateChecker(pub, _URL, fetch=_fetch_factory(manifest, sign_bytes(manifest, priv)))


def test_manifest_not_object_returns_none() -> None:
    assert _signed_checker(b"[1, 2, 3]").check("1.0.0") is None


def test_manifest_missing_version_returns_none() -> None:
    manifest = json.dumps({"channel": "stable"}).encode("utf-8")
    assert _signed_checker(manifest).check("1.0.0") is None


def test_manifest_artifacts_not_dict_still_reports() -> None:
    manifest = json.dumps({"version": "9.0.0", "channel": "stable", "artifacts": "oops"}).encode(
        "utf-8"
    )
    info = _signed_checker(manifest).check("1.0.0")
    assert info is not None
    assert info.artifacts == ()


def test_manifest_skips_invalid_artifact_specs() -> None:
    manifest = json.dumps(
        {
            "version": "9.0.0",
            "channel": "stable",
            "artifacts": {"win-x64": {"url": "u"}, "linux-x64": {"url": "u", "sha256": "s"}},
        }
    ).encode("utf-8")
    info = _signed_checker(manifest).check("1.0.0")
    assert info is not None
    assert [a.platform for a in info.artifacts] == ["linux-x64"]  # win-x64 lacks sha256
