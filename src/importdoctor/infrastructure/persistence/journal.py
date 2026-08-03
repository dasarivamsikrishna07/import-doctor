"""``NdjsonJournal``: the write-ahead applied-fix journal (:class:`RecoveryJournal` adapter).

One committed transaction per line (NDJSON), each line an object ``{"record": ..., "checksum":
"sha256:..."}``. Appends are ``write`` + ``flush`` + ``fsync`` — the durability point. On read,
lines are validated in order and the first corrupt/torn line (and everything after) is dropped,
with the result flagged ``partial`` so the restore prompt can report a partial recovery.

Compaction rewrites the file atomically (temp + fsync + ``os.replace``), keeping only records
after a checkpoint ``seq``. See ``docs/02-architecture/08-crash-recovery.md`` §4/§6/§9.
"""

from __future__ import annotations

import hashlib
import json
import os
import uuid
from collections.abc import Iterable
from pathlib import Path

from importdoctor.domain.models.recovery import JournalReadResult, JournalRecord

_CHECKSUM_PREFIX = "sha256:"


def _checksum(record_dict: dict[str, object]) -> str:
    canonical = json.dumps(record_dict, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return _CHECKSUM_PREFIX + hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _encode_line(record: JournalRecord) -> str:
    body = record.to_dict()
    return json.dumps({"record": body, "checksum": _checksum(body)}, ensure_ascii=False)


def _decode_line(line: str) -> JournalRecord | None:
    """Parse and integrity-check one line; ``None`` if torn/corrupt/tampered."""
    try:
        parsed = json.loads(line)
    except json.JSONDecodeError:
        return None
    if not isinstance(parsed, dict):
        return None
    body = parsed.get("record")
    checksum = parsed.get("checksum")
    if not isinstance(body, dict) or not isinstance(checksum, str):
        return None
    if _checksum(body) != checksum:
        return None
    try:
        return JournalRecord.from_dict(body)
    except (KeyError, TypeError, ValueError):
        return None


class NdjsonJournal:
    """Filesystem :class:`~importdoctor.domain.ports.RecoveryJournal` implementation."""

    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)

    def exists(self) -> bool:
        """True if a journal file is present."""
        return self._path.is_file()

    def append(self, record: JournalRecord) -> None:
        """Append one transaction record durably (append + flush + fsync)."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        line = _encode_line(record) + "\n"
        with self._path.open("a", encoding="utf-8") as handle:
            handle.write(line)
            handle.flush()
            os.fsync(handle.fileno())

    def read_valid(self) -> JournalReadResult:
        """Read all valid records in order, dropping the first torn/corrupt line onward."""
        if not self._path.is_file():
            return JournalReadResult(records=(), partial=False)
        raw = self._path.read_text(encoding="utf-8")
        if not raw:
            return JournalReadResult(records=(), partial=False)
        text = raw[:-1] if raw.endswith("\n") else raw
        records: list[JournalRecord] = []
        partial = False
        for line in text.split("\n"):
            record = _decode_line(line)
            if record is None:
                partial = True  # torn/corrupt line: stop; recovery is incomplete
                break
            records.append(record)
        return JournalReadResult(records=tuple(records), partial=partial)

    def compact(self, keep_after_seq: int) -> None:
        """Rewrite the log atomically, keeping only records with ``seq > keep_after_seq``."""
        kept = [r for r in self.read_valid().records if r.seq > keep_after_seq]
        self._rewrite(kept)

    def clear(self) -> None:
        """Remove the journal file (idempotent)."""
        self._path.unlink(missing_ok=True)

    def _rewrite(self, records: Iterable[JournalRecord]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._path.parent / f".importdoctor-{uuid.uuid4().hex}.tmp"
        payload = "".join(_encode_line(r) + "\n" for r in records).encode("utf-8")
        committed = False
        try:
            with tmp.open("wb") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp, self._path)
            committed = True
        finally:
            if not committed:
                tmp.unlink(missing_ok=True)
