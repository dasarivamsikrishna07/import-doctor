"""Tests for :class:`RecoveryService` (journaling, crash detection, restore)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest

from importdoctor.application.services.import_service import ImportService
from importdoctor.application.services.recovery_service import (
    RecoveryService,
    RecoveryStatus,
)
from importdoctor.application.services.session_service import SessionService
from importdoctor.domain.errors import SessionError
from importdoctor.domain.models.fix import CellEdit, FixType
from importdoctor.domain.models.issue import CellRef
from importdoctor.domain.models.recovery import JournalRecord
from importdoctor.domain.models.session import ParseOptions, Session
from importdoctor.infrastructure.dataset.arrow_dataset import ArrowDatasetFactory
from importdoctor.infrastructure.persistence.app_lock import AppLock
from importdoctor.infrastructure.persistence.journal import NdjsonJournal
from importdoctor.infrastructure.persistence.session_store import (
    FileSessionStore,
    compute_sha256,
    source_ref_for,
)
from importdoctor.infrastructure.registry import build_default_registry


@dataclass
class _Harness:
    service: RecoveryService
    store: FileSessionStore
    journal: NdjsonJournal
    lock: AppLock
    data_dir: Path


def _harness(tmp_path: Path) -> _Harness:
    data_dir = tmp_path / "recovery"
    store = FileSessionStore(data_dir)
    journal = NdjsonJournal(data_dir / "journal.ndjson")
    lock = AppLock(data_dir / "app.lock")
    sessions = SessionService(
        store,
        ImportService(build_default_registry(), ArrowDatasetFactory()),
        source_hasher=compute_sha256,
    )
    service = RecoveryService(lock, journal, store, sessions)
    return _Harness(service, store, journal, lock, data_dir)


def _csv(tmp_path: Path) -> Path:
    file = tmp_path / "people.csv"
    file.write_text("name,age\nalice,30\nbob,25\n", encoding="utf-8")
    return file


def _session(tmp_path: Path) -> Session:
    return Session(
        session_id="ws-1",
        source_ref=source_ref_for(_csv(tmp_path), "csv"),
        parse_options=ParseOptions(),
    )


def _edit(row: int, new: str) -> CellEdit:
    return CellEdit(CellRef(row, "name"), "old", new, FixType.REFORMAT)


def test_record_transaction_is_write_ahead(tmp_path: Path) -> None:
    h = _harness(tmp_path)
    session = _session(tmp_path)
    h.service.start_workspace(session)
    rec1 = h.service.record_transaction(session, [_edit(0, "ALICE")], "fix a")
    rec2 = h.service.record_transaction(session, [_edit(1, "BOB")], "fix b")
    assert (rec1.seq, rec2.seq) == (1, 2)
    assert [r.seq for r in h.journal.read_valid().records] == [1, 2]
    assert len(session.fix_journal) == 2  # live session updated too
    h.service.finish()


def test_start_workspace_baselines_snapshot_and_clears_journal(tmp_path: Path) -> None:
    h = _harness(tmp_path)
    # stale journal from a previous run
    h.journal.append(JournalRecord(seq=9, label="old", edits=()))
    session = _session(tmp_path)
    h.service.start_workspace(session)
    assert h.journal.read_valid().records == ()
    assert h.store.has_recovery() is True


def test_checkpoint_snapshots_and_compacts(tmp_path: Path) -> None:
    h = _harness(tmp_path)
    session = _session(tmp_path)
    h.service.start_workspace(session)
    h.service.record_transaction(session, [_edit(0, "ALICE")], "fix a")
    h.service.record_transaction(session, [_edit(1, "BOB")], "fix b")
    h.service.checkpoint(session)
    # After a checkpoint the snapshot holds all edits and the journal is compacted away.
    assert h.journal.read_valid().records == ()
    assert h.store.load_recovery() == session


def test_poll_fresh_start_not_recoverable(tmp_path: Path) -> None:
    h = _harness(tmp_path)
    status = h.service.poll()
    assert status.recoverable is False
    assert status.another_instance is False
    h.service.finish()


def test_poll_detects_crash_with_unsaved_work(tmp_path: Path) -> None:
    h = _harness(tmp_path)
    session = _session(tmp_path)
    # Simulate a crashed run: snapshot + journal on disk + a stale (non-empty) lock file.
    h.store.autosave(session)
    h.journal.append(JournalRecord(seq=1, label="fix a", edits=(_edit(0, "ALICE"),)))
    (h.data_dir / "app.lock").write_text('{"pid": 999999}', encoding="utf-8")

    status = h.service.poll()

    assert status.recoverable is True
    assert status.session == session
    assert status.recovered_transactions == 1
    assert status.partial is False
    h.service.finish()


def test_poll_reports_another_running_instance(tmp_path: Path) -> None:
    h = _harness(tmp_path)
    other = AppLock(h.data_dir / "app.lock")
    assert other.acquire().acquired is True  # a live instance holds the lock
    status = h.service.poll()
    assert status.recoverable is False
    assert status.another_instance is True
    other.release()


def test_poll_ignores_corrupt_snapshot(tmp_path: Path) -> None:
    h = _harness(tmp_path)
    (h.data_dir).mkdir(parents=True, exist_ok=True)
    (h.data_dir / "autosave.iddoc").write_text("{corrupt", encoding="utf-8")
    (h.data_dir / "app.lock").write_text('{"pid": 999999}', encoding="utf-8")
    status = h.service.poll()
    assert status.recoverable is False  # corruption never crashes startup
    h.service.finish()


def test_restore_replays_snapshot_and_journal(tmp_path: Path) -> None:
    h = _harness(tmp_path)
    session = _session(tmp_path)
    # Snapshot captured an earlier committed edit; the journal holds a later one.
    session.record([_edit(0, "ALICE")])
    h.store.autosave(session)
    h.journal.append(JournalRecord(seq=1, label="fix b", edits=(_edit(1, "BOB"),)))
    (h.data_dir / "app.lock").write_text('{"pid": 999999}', encoding="utf-8")

    status = h.service.poll()
    result = h.service.restore(status, verify_source=False)

    ds = result.parse_result.dataset
    assert ds.get(0, "name") == "ALICE"  # from snapshot fix_journal
    assert ds.get(1, "name") == "BOB"  # from post-snapshot journal record
    assert result.recovered_transactions == 1
    assert result.partial is False
    h.service.finish()


def test_restore_without_recoverable_session_raises(tmp_path: Path) -> None:
    h = _harness(tmp_path)
    status = RecoveryStatus(recoverable=False, another_instance=False, session=None)
    with pytest.raises(SessionError, match="no recoverable session"):
        h.service.restore(status)


def test_discard_clears_artifacts_but_keeps_lock(tmp_path: Path) -> None:
    h = _harness(tmp_path)
    session = _session(tmp_path)
    h.service.poll()  # acquires the lock
    h.service.start_workspace(session)
    h.service.record_transaction(session, [_edit(0, "ALICE")], "fix a")
    h.service.discard()
    assert h.store.has_recovery() is False
    assert h.journal.exists() is False
    # Lock still held: a second instance cannot acquire it.
    assert AppLock(h.data_dir / "app.lock").acquire().another_instance is True
    h.service.finish()


def test_finish_clears_and_releases(tmp_path: Path) -> None:
    h = _harness(tmp_path)
    session = _session(tmp_path)
    h.service.poll()
    h.service.start_workspace(session)
    h.service.finish()
    assert h.store.has_recovery() is False
    assert h.journal.exists() is False
    # Lock released, so a fresh acquire succeeds cleanly.
    assert AppLock(h.data_dir / "app.lock").acquire().acquired is True
