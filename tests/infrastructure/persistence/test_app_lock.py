"""Tests for :class:`AppLock` (single-instance + abnormal-exit detection)."""

from __future__ import annotations

from pathlib import Path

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
