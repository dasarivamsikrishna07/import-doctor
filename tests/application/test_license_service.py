"""Tests for the LicenseService entitlement gating."""

from __future__ import annotations

from importdoctor.application.services.license_service import LicenseService
from importdoctor.domain.models.license import Edition, License, LicenseType


def test_defaults_to_free() -> None:
    svc = LicenseService()
    assert svc.edition is Edition.FREE
    assert svc.is_pro() is False
    assert svc.is_at_least(Edition.FREE) is True


def test_pro_license_gates() -> None:
    svc = LicenseService(License(Edition.PRO, LicenseType.PERPETUAL))
    assert svc.is_pro() is True
    assert svc.is_at_least(Edition.PRO) is True
    assert svc.is_at_least(Edition.ENTERPRISE) is False


def test_set_license_and_features() -> None:
    svc = LicenseService()
    svc.set_license(License(Edition.ENTERPRISE, LicenseType.PERPETUAL, features=frozenset({"sso"})))
    assert svc.is_at_least(Edition.ENTERPRISE) is True
    assert svc.has_feature("sso") is True
    assert svc.has_feature("missing") is False
