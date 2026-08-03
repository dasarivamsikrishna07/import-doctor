"""Tests for :class:`FileSessionStore` and its filesystem helpers."""

from __future__ import annotations

from pathlib import Path

import pytest

from importdoctor.domain.errors import SessionError
from importdoctor.domain.models.session import ParseOptions, Session, SourceRef
from importdoctor.infrastructure.persistence.session_store import (
    FileSessionStore,
    compute_sha256,
    source_ref_for,
)


def _session(session_id: str = "ws-1", path: str = "/data/a.csv") -> Session:
    return Session(
        session_id=session_id,
        source_ref=SourceRef(
            path=path,
            size_bytes=10,
            mtime=1.0,
            format="csv",
            display_name=Path(path).name,
        ),
        parse_options=ParseOptions(encoding="utf-8"),
    )


def test_save_then_load_round_trips(tmp_path: Path) -> None:
    store = FileSessionStore(tmp_path)
    target = tmp_path / "work.iddoc"
    session = _session()
    store.save(session, str(target))
    assert target.is_file()
    assert store.load(str(target)) == session


def test_save_is_atomic_no_temp_left_behind(tmp_path: Path) -> None:
    store = FileSessionStore(tmp_path)
    store.save(_session(), str(tmp_path / "work.iddoc"))
    assert not list(tmp_path.glob(".importdoctor-*.tmp"))


def test_load_missing_file_raises_session_error(tmp_path: Path) -> None:
    store = FileSessionStore(tmp_path)
    with pytest.raises(SessionError, match="Could not read"):
        store.load(str(tmp_path / "nope.iddoc"))


def test_load_invalid_json_raises_session_error(tmp_path: Path) -> None:
    bad = tmp_path / "bad.iddoc"
    bad.write_text("{not json", encoding="utf-8")
    store = FileSessionStore(tmp_path)
    with pytest.raises(SessionError, match="not valid JSON"):
        store.load(str(bad))


def test_load_non_object_json_raises_session_error(tmp_path: Path) -> None:
    bad = tmp_path / "arr.iddoc"
    bad.write_text("[1, 2, 3]", encoding="utf-8")
    store = FileSessionStore(tmp_path)
    with pytest.raises(SessionError, match="must contain a JSON object"):
        store.load(str(bad))


def test_autosave_and_recovery_cycle(tmp_path: Path) -> None:
    store = FileSessionStore(tmp_path)
    assert store.has_recovery() is False
    assert store.load_recovery() is None
    session = _session("ws-recover")
    store.autosave(session)
    assert store.has_recovery() is True
    assert store.load_recovery() == session
    store.clear_recovery()
    assert store.has_recovery() is False
    store.clear_recovery()  # idempotent


def test_load_recovery_corrupt_raises(tmp_path: Path) -> None:
    store = FileSessionStore(tmp_path)
    store.autosave(_session())
    (tmp_path / "autosave.iddoc").write_text("{bad", encoding="utf-8")
    with pytest.raises(SessionError):
        store.load_recovery()


def test_list_recent_tracks_saves_most_recent_first(tmp_path: Path) -> None:
    store = FileSessionStore(tmp_path)
    store.save(_session("a", "/data/a.csv"), str(tmp_path / "a.iddoc"))
    store.save(_session("b", "/data/b.csv"), str(tmp_path / "b.iddoc"))
    recent = store.list_recent()
    assert [ref.path for ref in recent] == ["/data/b.csv", "/data/a.csv"]


def test_list_recent_dedupes_same_source(tmp_path: Path) -> None:
    store = FileSessionStore(tmp_path)
    store.save(_session("a", "/data/a.csv"), str(tmp_path / "a1.iddoc"))
    store.save(_session("b", "/data/b.csv"), str(tmp_path / "b.iddoc"))
    store.save(_session("a2", "/data/a.csv"), str(tmp_path / "a2.iddoc"))
    paths = [ref.path for ref in store.list_recent()]
    assert paths == ["/data/a.csv", "/data/b.csv"]


def test_list_recent_respects_limit(tmp_path: Path) -> None:
    store = FileSessionStore(tmp_path, recent_limit=2)
    for i in range(4):
        store.save(_session(f"s{i}", f"/data/{i}.csv"), str(tmp_path / f"{i}.iddoc"))
    paths = [ref.path for ref in store.list_recent()]
    assert paths == ["/data/3.csv", "/data/2.csv"]


def test_list_recent_empty_when_no_index(tmp_path: Path) -> None:
    assert FileSessionStore(tmp_path).list_recent() == ()


def test_list_recent_tolerates_corrupt_index(tmp_path: Path) -> None:
    (tmp_path / "recent.json").write_text("{not a list", encoding="utf-8")
    assert FileSessionStore(tmp_path).list_recent() == ()


def test_list_recent_skips_malformed_entries(tmp_path: Path) -> None:
    (tmp_path / "recent.json").write_text(
        '[{"path": "/ok.csv", "size_bytes": 1, "mtime": 0.0, "format": "csv"}, '
        '{"bogus": true}, 42]',
        encoding="utf-8",
    )
    recent = FileSessionStore(tmp_path).list_recent()
    assert [ref.path for ref in recent] == ["/ok.csv"]


def test_list_recent_tolerates_non_list_json(tmp_path: Path) -> None:
    (tmp_path / "recent.json").write_text('{"not": "a list"}', encoding="utf-8")
    assert FileSessionStore(tmp_path).list_recent() == ()


def test_save_failure_removes_temp_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import importdoctor.infrastructure.persistence.session_store as mod

    def boom(_src: object, _dst: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(mod.os, "replace", boom)
    store = FileSessionStore(tmp_path)
    with pytest.raises(OSError, match="disk full"):
        store.save(_session(), str(tmp_path / "work.iddoc"))
    assert not list(tmp_path.glob(".importdoctor-*.tmp"))


def test_compute_sha256_matches_hashlib(tmp_path: Path) -> None:
    import hashlib

    file = tmp_path / "f.bin"
    payload = b"hello world" * 1000
    file.write_bytes(payload)
    assert compute_sha256(file) == hashlib.sha256(payload).hexdigest()


def test_source_ref_for_populates_metadata(tmp_path: Path) -> None:
    file = tmp_path / "people.csv"
    file.write_text("name\nalice\n", encoding="utf-8")
    ref = source_ref_for(file, "csv")
    assert ref.display_name == "people.csv"
    assert ref.format == "csv"
    assert ref.size_bytes == file.stat().st_size
    assert ref.sha256 == compute_sha256(file)


def test_source_ref_for_can_skip_hash(tmp_path: Path) -> None:
    file = tmp_path / "people.csv"
    file.write_text("name\nalice\n", encoding="utf-8")
    assert source_ref_for(file, "csv", with_hash=False).sha256 == ""
