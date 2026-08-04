"""Tests for :class:`SessionService` (capture / save / open / restore / recovery)."""

from __future__ import annotations

from pathlib import Path

import pytest

from importdoctor.application.services.import_service import ImportService
from importdoctor.application.services.session_service import SessionService
from importdoctor.domain.errors import SessionError
from importdoctor.domain.models.fix import CellEdit, FixType
from importdoctor.domain.models.issue import CellRef
from importdoctor.domain.models.session import ParseOptions, ViewState
from importdoctor.infrastructure.dataset.arrow_dataset import ArrowDatasetFactory
from importdoctor.infrastructure.persistence.session_store import (
    FileSessionStore,
    compute_sha256,
    source_ref_for,
)
from importdoctor.infrastructure.registry import build_default_registry


def _service(tmp_path: Path) -> SessionService:
    store = FileSessionStore(tmp_path / "data")
    imports = ImportService(build_default_registry(), ArrowDatasetFactory())
    return SessionService(store, imports, source_hasher=compute_sha256)


def _csv(tmp_path: Path) -> Path:
    file = tmp_path / "people.csv"
    file.write_text("name,age\nalice,30\nbob,25\n", encoding="utf-8")
    return file


def test_capture_generates_id_and_defaults(tmp_path: Path) -> None:
    ref = source_ref_for(_csv(tmp_path), "csv")
    session = _service(tmp_path).capture(ref, ParseOptions())
    assert session.session_id
    assert session.fix_journal == []
    assert session.view_state == ViewState()


def test_capture_preserves_supplied_state(tmp_path: Path) -> None:
    ref = source_ref_for(_csv(tmp_path), "csv")
    edit = CellEdit(CellRef(0, "name"), "alice", "ALICE", FixType.REFORMAT)
    session = _service(tmp_path).capture(
        ref,
        ParseOptions(),
        [edit],
        session_id="ws-x",
        active_profile="strict",
        view_state=ViewState(sort_column="age"),
    )
    assert session.session_id == "ws-x"
    assert session.fix_journal == [edit]
    assert session.active_profile == "strict"
    assert session.view_state.sort_column == "age"


def test_describe_source_builds_ref_with_hash(tmp_path: Path) -> None:
    service = _service(tmp_path)
    csv = _csv(tmp_path)
    ref = service.describe_source(str(csv), "csv")
    assert ref.path == str(csv)
    assert ref.format == "csv"
    assert ref.display_name == "people.csv"
    assert ref.size_bytes > 0
    assert ref.sha256 == compute_sha256(csv)  # integrity hash matches the file


def test_describe_source_without_hasher_leaves_hash_empty(tmp_path: Path) -> None:
    store = FileSessionStore(tmp_path / "data")
    imports = ImportService(build_default_registry(), ArrowDatasetFactory())
    service = SessionService(store, imports)  # no hasher
    ref = service.describe_source(str(_csv(tmp_path)), "csv")
    assert ref.sha256 == ""


def test_save_open_round_trip_and_recent(tmp_path: Path) -> None:
    service = _service(tmp_path)
    ref = source_ref_for(_csv(tmp_path), "csv")
    session = service.capture(ref, ParseOptions())
    target = tmp_path / "work.iddoc"
    service.save(session, str(target))
    assert service.open(str(target)) == session
    assert [r.path for r in service.recent()] == [ref.path]


def test_restore_reparses_and_replays_journal(tmp_path: Path) -> None:
    service = _service(tmp_path)
    csv = _csv(tmp_path)
    ref = source_ref_for(csv, "csv")
    edit = CellEdit(CellRef(0, "name"), "alice", "ALICE", FixType.REFORMAT)
    session = service.capture(ref, ParseOptions(), [edit])

    result = service.restore(session)

    assert result.dataset.n_rows() == 2
    assert result.dataset.get(0, "name") == "ALICE"  # replayed edit
    assert result.dataset.get(1, "name") == "bob"  # untouched


def test_restore_detects_changed_source(tmp_path: Path) -> None:
    service = _service(tmp_path)
    csv = _csv(tmp_path)
    ref = source_ref_for(csv, "csv")
    session = service.capture(ref, ParseOptions())
    csv.write_text("name,age\nchanged,1\n", encoding="utf-8")  # mutate after capture
    with pytest.raises(SessionError, match="has changed"):
        service.restore(session)


def test_restore_skips_verification_when_requested(tmp_path: Path) -> None:
    service = _service(tmp_path)
    csv = _csv(tmp_path)
    ref = source_ref_for(csv, "csv")
    session = service.capture(ref, ParseOptions())
    csv.write_text("name,age\nchanged,1\n", encoding="utf-8")
    result = service.restore(session, verify_source=False)
    assert result.dataset.get(0, "name") == "changed"


def test_restore_without_hasher_does_not_verify(tmp_path: Path) -> None:
    store = FileSessionStore(tmp_path / "data")
    imports = ImportService(build_default_registry(), ArrowDatasetFactory())
    service = SessionService(store, imports)  # no source_hasher
    csv = _csv(tmp_path)
    ref = source_ref_for(csv, "csv")
    session = service.capture(ref, ParseOptions())
    csv.write_text("name,age\nchanged,1\n", encoding="utf-8")
    # No hasher => integrity not checked; restore proceeds against the new content.
    assert service.restore(session).dataset.get(0, "name") == "changed"


def test_autosave_recovery_delegation(tmp_path: Path) -> None:
    service = _service(tmp_path)
    ref = source_ref_for(_csv(tmp_path), "csv")
    session = service.capture(ref, ParseOptions())
    assert service.has_recovery() is False
    service.autosave(session)
    assert service.has_recovery() is True
    assert service.load_recovery() == session
    service.clear_recovery()
    assert service.has_recovery() is False
