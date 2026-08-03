"""Ordered, idempotent configuration migrations (config doc §7).

``migrate`` runs steps ``v(n) → v(n+1)`` from the store's recorded ``meta/config_version`` up to
:data:`CONFIG_VERSION`, then records the new version. A config written by a *newer* app is left
untouched (forward-compatible; never downgraded). Same pattern as sessions/recovery.
"""

from __future__ import annotations

from collections.abc import Callable

from importdoctor.application.config.defaults import CONFIG_VERSION
from importdoctor.domain.ports import ConfigStore

# One entry per version transition; MIGRATIONS[i] upgrades v(i+1) -> v(i+2).
# Empty today (v1 is the initial schema); future steps append here.
MIGRATIONS: list[Callable[[ConfigStore], None]] = []


def migrate(store: ConfigStore) -> int:
    """Bring ``store`` up to :data:`CONFIG_VERSION`; return the resulting version.

    Newer-than-current configs are left as-is (returned unchanged). Steps are applied in order
    and the version is advanced after each.
    """
    current = store.get_int("meta/config_version", 1)
    if current >= CONFIG_VERSION:
        return current
    for step in MIGRATIONS[current - 1 : CONFIG_VERSION - 1]:
        step(store)
        current += 1
        store.set("meta/config_version", current)
    store.sync()
    return current
