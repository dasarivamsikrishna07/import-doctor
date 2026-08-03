"""Filesystem persistence adapters (config, session store, recovery journal, app lock)."""

from importdoctor.infrastructure.persistence.app_lock import AppLock
from importdoctor.infrastructure.persistence.config_store import (
    FileConfigStore,
    new_install_id,
)
from importdoctor.infrastructure.persistence.journal import NdjsonJournal
from importdoctor.infrastructure.persistence.session_store import (
    FileSessionStore,
    compute_sha256,
    source_ref_for,
)

__all__ = [
    "AppLock",
    "FileConfigStore",
    "FileSessionStore",
    "NdjsonJournal",
    "compute_sha256",
    "new_install_id",
    "source_ref_for",
]
