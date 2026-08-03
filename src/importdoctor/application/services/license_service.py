"""``LicenseService``: holds the active license and answers entitlement questions.

Qt-free. The composition root validates the license file (infrastructure) and installs the result
here; the UI and services query ``is_at_least`` / ``has_feature`` to gate Pro/Enterprise features.
Defaults to Free so the app is fully usable with no license.
See ``docs/08-delivery/03-licensing.md`` §7.
"""

from __future__ import annotations

from importdoctor.domain.models.license import FREE_LICENSE, Edition, License


class LicenseService:
    """Publishes the effective license and gates features on it."""

    def __init__(self, license_: License | None = None) -> None:
        self._license = license_ or FREE_LICENSE

    @property
    def license(self) -> License:
        """The active license (Free if none installed)."""
        return self._license

    def set_license(self, license_: License) -> None:
        """Install a validated license as the active entitlement state."""
        self._license = license_

    @property
    def edition(self) -> Edition:
        """The active edition."""
        return self._license.edition

    def is_at_least(self, edition: Edition) -> bool:
        """True if the active license unlocks at least ``edition``."""
        return self._license.allows(edition)

    def is_pro(self) -> bool:
        """True for Pro or Enterprise."""
        return self.is_at_least(Edition.PRO)

    def has_feature(self, feature: str) -> bool:
        """True if a fine-grained feature flag is unlocked."""
        return self._license.has_feature(feature)
