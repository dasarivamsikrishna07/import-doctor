"""Tests for :class:`NdjsonJournal` (append/read/compact/clear + torn-line handling)."""

from __future__ import annotations

from pathlib import Path

from importdoctor.domain.models.fix import CellEdit, FixType
from importdoctor.domain.models.issue import CellRef
from importdoctor.domain.models.recovery import JournalRecord
from importdoctor.infrastructure.persistence.journal import NdjsonJournal


def _record(seq: int) -> JournalRecord:
    return JournalRecord(
        seq=seq,
        label=f"fix {seq}",
        edits=(CellEdit(CellRef(seq, "c"), "old", f"new{seq}", FixType.EDIT),),
        rule_id="r",
    )


def test_append_then_read_round_trips(tmp_path: Path) -> None:
    journal = NdjsonJournal(tmp_path / "journal.ndjson")
    journal.append(_record(1))
    journal.append(_record(2))
    result = journal.read_valid()
    assert [r.seq for r in result.records] == [1, 2]
    assert result.partial is False


def test_read_missing_file_is_empty(tmp_path: Path) -> None:
    result = NdjsonJournal(tmp_path / "nope.ndjson").read_valid()
    assert result.records == ()
    assert result.partial is False


def test_read_empty_file_is_empty(tmp_path: Path) -> None:
    path = tmp_path / "journal.ndjson"
    path.write_text("", encoding="utf-8")
    assert NdjsonJournal(path).read_valid().records == ()


def test_exists_reflects_file_presence(tmp_path: Path) -> None:
    journal = NdjsonJournal(tmp_path / "journal.ndjson")
    assert journal.exists() is False
    journal.append(_record(1))
    assert journal.exists() is True


def test_torn_trailing_line_dropped_and_flagged(tmp_path: Path) -> None:
    path = tmp_path / "journal.ndjson"
    journal = NdjsonJournal(path)
    journal.append(_record(1))
    journal.append(_record(2))
    with path.open("a", encoding="utf-8") as handle:
        handle.write('{"record": {"seq": 3, "label": "torn"')  # truncated, no newline
    result = journal.read_valid()
    assert [r.seq for r in result.records] == [1, 2]
    assert result.partial is True


def test_bad_checksum_line_is_treated_as_corrupt(tmp_path: Path) -> None:
    path = tmp_path / "journal.ndjson"
    journal = NdjsonJournal(path)
    journal.append(_record(1))
    with path.open("a", encoding="utf-8") as handle:
        handle.write('{"record": {"seq": 2, "label": "x", "ops": []}, "checksum": "sha256:bad"}\n')
    journal.append(_record(3))  # valid, but after the corrupt line
    result = journal.read_valid()
    assert [r.seq for r in result.records] == [1]  # stops at first corrupt line
    assert result.partial is True


def test_non_object_line_is_corrupt(tmp_path: Path) -> None:
    path = tmp_path / "journal.ndjson"
    path.write_text("[1, 2, 3]\n", encoding="utf-8")
    result = NdjsonJournal(path).read_valid()
    assert result.records == ()
    assert result.partial is True


def test_missing_checksum_field_is_corrupt(tmp_path: Path) -> None:
    path = tmp_path / "journal.ndjson"
    path.write_text('{"record": {"seq": 1, "label": "x", "ops": []}}\n', encoding="utf-8")
    assert NdjsonJournal(path).read_valid().partial is True


def test_valid_checksum_but_malformed_body_is_corrupt(tmp_path: Path) -> None:
    import json

    from importdoctor.infrastructure.persistence.journal import _checksum

    body = {"seq": 1, "label": "x"}  # valid JSON + checksum, but missing 'ops' -> from_dict fails
    line = json.dumps({"record": body, "checksum": _checksum(body)})
    path = tmp_path / "journal.ndjson"
    path.write_text(line + "\n", encoding="utf-8")
    result = NdjsonJournal(path).read_valid()
    assert result.records == ()
    assert result.partial is True


def test_compact_keeps_only_records_after_seq(tmp_path: Path) -> None:
    path = tmp_path / "journal.ndjson"
    journal = NdjsonJournal(path)
    for seq in (1, 2, 3, 4):
        journal.append(_record(seq))
    journal.compact(keep_after_seq=2)
    result = journal.read_valid()
    assert [r.seq for r in result.records] == [3, 4]
    # Re-serialized lines remain valid after compaction.
    assert result.partial is False


def test_compact_to_empty(tmp_path: Path) -> None:
    path = tmp_path / "journal.ndjson"
    journal = NdjsonJournal(path)
    journal.append(_record(1))
    journal.compact(keep_after_seq=5)
    assert journal.read_valid().records == ()


def test_compact_leaves_no_temp_file(tmp_path: Path) -> None:
    journal = NdjsonJournal(tmp_path / "journal.ndjson")
    journal.append(_record(1))
    journal.compact(keep_after_seq=0)
    assert not list(tmp_path.glob(".importdoctor-*.tmp"))


def test_clear_removes_file(tmp_path: Path) -> None:
    journal = NdjsonJournal(tmp_path / "journal.ndjson")
    journal.append(_record(1))
    journal.clear()
    assert journal.exists() is False
    journal.clear()  # idempotent


def test_compact_write_failure_removes_temp(tmp_path: Path, monkeypatch) -> None:
    import importdoctor.infrastructure.persistence.journal as mod

    journal = NdjsonJournal(tmp_path / "journal.ndjson")
    journal.append(_record(1))

    def boom(_src: object, _dst: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(mod.os, "replace", boom)
    try:
        journal.compact(keep_after_seq=0)
    except OSError:
        pass
    assert not list(tmp_path.glob(".importdoctor-*.tmp"))
