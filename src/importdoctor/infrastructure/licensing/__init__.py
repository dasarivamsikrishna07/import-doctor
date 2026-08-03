"""Offline license validation (Ed25519). No phone-home."""

from importdoctor.infrastructure.licensing.license_validator import (
    LicenseValidator,
    encode_license,
)

__all__ = ["LicenseValidator", "encode_license"]
