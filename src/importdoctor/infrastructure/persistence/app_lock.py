"""``AppLock``: single-instance lock + abnormal-exit detector (:class:`ProcessLock` adapter).

Backed by ``recovery/app.lock`` holding this process's pid under an OS advisory lock
(``fcntl.flock`` on POSIX, ``msvcrt.locking`` on Windows). The advisory lock is released by the
kernel when the holder dies, so an exclusive lock we *can* acquire over a non-empty lock file
means the previous holder crashed without cleanup — that stale reclaim is the crash signal. A
lock we *cannot* acquire means another instance is live. See
``docs/02-architecture/08-crash-recovery.md`` §7.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from importdoctor.domain.ports import LockAcquisition

if sys.platform == "win32":  # pragma: no cover - exercised only on Windows
    import msvcrt
else:
    import fcntl


class AppLock:
    """Filesystem :class:`~importdoctor.domain.ports.ProcessLock` implementation."""

    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)
        self._fd: int | None = None

    def acquire(self) -> LockAcquisition:
        """Take the advisory lock, reporting single-instance and stale-reclaim outcomes."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        pre_existing = self._path.is_file() and bool(self._path.read_text(encoding="utf-8").strip())
        fd = os.open(self._path, os.O_RDWR | os.O_CREAT, 0o644)
        if not self._try_lock(fd):
            os.close(fd)
            return LockAcquisition(acquired=False, another_instance=True, stale_reclaimed=False)
        os.ftruncate(fd, 0)
        os.write(fd, json.dumps({"pid": os.getpid()}).encode("utf-8"))
        os.fsync(fd)
        self._fd = fd
        return LockAcquisition(
            acquired=True,
            another_instance=False,
            stale_reclaimed=pre_existing,
        )

    def release(self) -> None:
        """Release and remove the lock (idempotent)."""
        if self._fd is None:
            return
        try:
            self._unlock(self._fd)
        finally:
            os.close(self._fd)
            self._fd = None
            self._path.unlink(missing_ok=True)

    @staticmethod
    def _try_lock(fd: int) -> bool:
        if sys.platform == "win32":  # pragma: no cover - exercised only on Windows
            try:
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            except OSError:
                return False
            return True
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return False
        return True

    @staticmethod
    def _unlock(fd: int) -> None:
        if sys.platform == "win32":  # pragma: no cover - exercised only on Windows
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
        else:
            fcntl.flock(fd, fcntl.LOCK_UN)
