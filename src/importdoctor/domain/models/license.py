"""License value objects: editions, type, and the resolved :class:`License`.

Pure domain data (no crypto, no I/O). The infrastructure validator verifies a signed envelope and
produces one of these; the application ``LicenseService`` gates features on it. Free is the
always-available baseline — the product is fully usable offline with no license. See
``docs/08-delivery/03-licensing.md`` §3/§7.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class Edition(Enum):
    """Feature tier unlocked by a license (Free is the no-license baseline)."""

    FREE = "free"
    PRO = "pro"
    ENTERPRISE = "enterprise"

    @property
    def rank(self) -> int:
        """Ordering for ``>=`` tier checks: FREE < PRO < ENTERPRISE."""
        return {Edition.FREE: 0, Edition.PRO: 1, Edition.ENTERPRISE: 2}[self]


class LicenseType(Enum):
    """Whether a license is perpetual or a time-limited trial."""

    PERPETUAL = "perpetual"
    TRIAL = "trial"


@dataclass(frozen=True, slots=True)
class License:
    """A resolved license state (already validated and, for trials, expiry-checked)."""

    edition: Edition
    license_type: LicenseType
    trial_expires_at: float | None = None
    customer: str = ""
    features: frozenset[str] = field(default_factory=frozenset)
    key_id: str = ""

    def allows(self, edition: Edition) -> bool:
        """True if this license unlocks at least ``edition``'s tier."""
        return self.edition.rank >= edition.rank

    def has_feature(self, feature: str) -> bool:
        """True if a fine-grained feature flag is present."""
        return feature in self.features


FREE_LICENSE = License(edition=Edition.FREE, license_type=LicenseType.PERPETUAL)
"""The baseline state when no valid license is present."""
