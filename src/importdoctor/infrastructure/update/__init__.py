"""Signed auto-update check (offline-safe, user-disablable). The only optional network feature."""

from importdoctor.infrastructure.update.update_checker import UpdateChecker, is_newer

__all__ = ["UpdateChecker", "is_newer"]
