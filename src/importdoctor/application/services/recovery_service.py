"""Crash-recovery use case: write-ahead journaling, abnormal-exit detection, and restore.

Qt-free. Orchestrates the :class:`ProcessLock`, :class:`RecoveryJournal`, and
:class:`SessionStore` ports around :class:`SessionService` (which owns the deterministic
re-parse + replay). The durability contract (spec §4): every committed transaction is appended
to the journal and ``fsync``-ed *before* the UI reports it applied; a periodic checkpoint writes
a full session snapshot and compacts the journal, bounding replay time.

On startup :meth:`poll` acquires the single-instance lock and, if a prior crash is detected
(stale lock reclaimed + a snapshot present), reports recoverable work for the restore prompt.
See ``docs/02-architecture/08-crash-recovery.md``.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from importdoctor.application.services.session_service import SessionService
from importdoctor.domain.errors import SessionError
from importdoctor.domain.models.fix import CellEdit
from importdoctor.domain.models.parsing import ParseResult
from importdoctor.domain.models.recovery import JournalRecord
from importdoctor.domain.models.session import Session
from importdoctor.domain.ports import (
    CancellationToken,
    ProcessLock,
    ProgressFn,
    RecoveryJournal,
    SessionStore,
)


@dataclass(frozen=True)
class RecoveryStatus:
    """The startup recovery assessment produced by :meth:`RecoveryService.poll`.

    Attributes:
        recoverable: True if unsaved work from an abnormal exit can be restored.
        another_instance: True if a live second instance already holds the lock.
        session: The recoverable snapshot session (``None`` unless ``recoverable``).
        recovered_transactions: Committed transactions found in the journal beyond the snapshot.
        partial: True if the journal had a torn/corrupt trailing line (incomplete recovery).
    """

    recoverable: bool
    another_instance: bool
    session: Session | None = None
    recovered_transactions: int = 0
    partial: bool = False


@dataclass(frozen=True)
class RestoreResult:
    """The outcome of :meth:`RecoveryService.restore`."""

    parse_result: ParseResult
    recovered_transactions: int
    partial: bool


class RecoveryService:
    """Manages write-ahead journaling, abnormal-exit detection, and restore.

    Args:
        lock: Single-instance / crash-detection lock.
        journal: Write-ahead applied-fix journal.
        store: Session snapshot store (autosave/recovery).
        session_service: Provides the deterministic re-parse + replay for restore.
    """

    def __init__(
        self,
        lock: ProcessLock,
        journal: RecoveryJournal,
        store: SessionStore,
        session_service: SessionService,
    ) -> None:
        self._lock = lock
        self._journal = journal
        self._store = store
        self._sessions = session_service
        self._next_seq = 1

    # --- startup / lifecycle -----------------------------------------------------------------

    def poll(self) -> RecoveryStatus:
        """Acquire the lock and assess whether recoverable work is present.

        Corrupt recovery artifacts never crash startup (spec §9): a snapshot that cannot be read
        is treated as non-recoverable.
        """
        acquisition = self._lock.acquire()
        if not acquisition.acquired:
            return RecoveryStatus(recoverable=False, another_instance=True)
        snapshot = self._load_snapshot_safely()
        read = self._journal.read_valid()
        recoverable = acquisition.stale_reclaimed and snapshot is not None
        if not recoverable:
            return RecoveryStatus(recoverable=False, another_instance=False)
        # Continue numbering after the highest journaled seq so new commits stay ordered.
        self._next_seq = max((r.seq for r in read.records), default=0) + 1
        return RecoveryStatus(
            recoverable=True,
            another_instance=False,
            session=snapshot,
            recovered_transactions=read.recovered_count,
            partial=read.partial,
        )

    def start_workspace(self, session: Session) -> None:
        """Begin protecting a freshly opened workspace: baseline snapshot + empty journal."""
        self._store.autosave(session)
        self._journal.clear()
        self._next_seq = 1

    def finish(self) -> None:
        """Clean-exit path: drop recovery artifacts and release the lock."""
        self._store.clear_recovery()
        self._journal.clear()
        self._lock.release()

    def discard(self) -> None:
        """Discard recoverable work (user declined restore); keep running under the held lock."""
        self._store.clear_recovery()
        self._journal.clear()

    # --- steady-state durability -------------------------------------------------------------

    def record_transaction(
        self,
        session: Session,
        edits: Sequence[CellEdit],
        label: str,
        rule_id: str | None = None,
    ) -> JournalRecord:
        """Journal one committed transaction (write-ahead, fsync) and update the live session.

        This is the durability point: the record is durable on disk before the caller reports
        the fix as applied.
        """
        record = JournalRecord(
            seq=self._next_seq,
            label=label,
            edits=tuple(edits),
            rule_id=rule_id,
        )
        self._journal.append(record)  # [DURABILITY POINT] append + fsync
        session.record(edits)
        self._next_seq += 1
        return record

    def checkpoint(self, session: Session) -> None:
        """Write a full snapshot and compact the journal (bounds replay time)."""
        self._store.autosave(session)
        self._journal.compact(self._next_seq - 1)

    # --- restore -----------------------------------------------------------------------------

    def restore(
        self,
        status: RecoveryStatus,
        *,
        cancel: CancellationToken | None = None,
        on_progress: ProgressFn | None = None,
        verify_source: bool = True,
    ) -> RestoreResult:
        """Re-parse the source and replay snapshot + post-snapshot journal edits.

        Raises:
            SessionError: If ``status`` is not recoverable, or the source changed (when verified).
        """
        session = status.session
        if session is None:
            raise SessionError("There is no recoverable session to restore.")
        read = self._journal.read_valid()
        # Snapshot holds edits up to the last checkpoint; the journal holds those after it.
        session.fix_journal.extend(edit for record in read.records for edit in record.edits)
        result = self._sessions.restore(
            session,
            cancel=cancel,
            on_progress=on_progress,
            verify_source=verify_source,
        )
        return RestoreResult(
            parse_result=result,
            recovered_transactions=read.recovered_count,
            partial=read.partial,
        )

    def _load_snapshot_safely(self) -> Session | None:
        try:
            return self._store.load_recovery()
        except SessionError:
            return None  # corruption never crashes startup (spec §9)
