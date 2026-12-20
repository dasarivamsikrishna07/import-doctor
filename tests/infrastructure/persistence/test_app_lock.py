"""Tests for :class:`AppLock` (single-instance + abnormal-exit detection)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from importdoctor.infrastructure.persistence.app_lock import AppLock


def test_fresh_acquire_is_clean(tmp_path: Path) -> None:
    lock = AppLock(tmp_path / "app.lock")
    acq = lock.acquire()
    assert acq.acquired is True
    assert acq.another_instance is False
    assert acq.stale_reclaimed is False  # no prior lock file
    lock.release()


def test_release_removes_lock_file(tmp_path: Path) -> None:
    path = tmp_path / "app.lock"
    lock = AppLock(path)
    lock.acquire()
    assert path.exists()
    lock.release()
    assert not path.exists()
    lock.release()  # idempotent


def test_second_live_instance_cannot_acquire(tmp_path: Path) -> None:
    path = tmp_path / "app.lock"
    first = AppLock(path)
    assert first.acquire().acquired is True
    second = AppLock(path)
    acq = second.acquire()
    assert acq.acquired is False
    assert acq.another_instance is True
    first.release()


def test_stale_lock_from_crash_is_reclaimed(tmp_path: Path) -> None:
    path = tmp_path / "app.lock"
    # Simulate a crashed prior run: a non-empty lock file with no live holder.
    path.write_text('{"pid": 999999}', encoding="utf-8")
    lock = AppLock(path)
    acq = lock.acquire()
    assert acq.acquired is True
    assert acq.stale_reclaimed is True  # crash signal
    lock.release()


def test_reacquire_after_release_is_clean(tmp_path: Path) -> None:
    path = tmp_path / "app.lock"
    lock = AppLock(path)
    lock.acquire()
    lock.release()
    # File removed on clean release, so the next acquire sees no stale lock.
    assert lock.acquire().stale_reclaimed is False
    lock.release()


def test_acquire_survives_unreadable_lock_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Simulate a Windows mandatory byte-lock: reading the lock file raises PermissionError.
    path = tmp_path / "app.lock"
    path.write_text('{"pid": 1}', encoding="utf-8")
    lock = AppLock(path)

    def boom(*_a: object, **_k: object) -> str:
        raise PermissionError("locked by another instance")

    monkeypatch.setattr(Path, "read_text", boom)
    acq = lock.acquire()  # must not raise
    assert acq.acquired is True
    assert acq.stale_reclaimed is True  # unreadable -> treated as pre-existing
    lock.release()


def test_acquire_reports_another_instance_when_open_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(*_a: object, **_k: object) -> int:
        raise PermissionError("denied")

    monkeypatch.setattr(os, "open", boom)
    acq = AppLock(tmp_path / "app.lock").acquire()  # must not raise
    assert acq.acquired is False
    assert acq.another_instance is True
