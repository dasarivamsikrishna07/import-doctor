"""``FileSessionStore``: JSON, filesystem-backed :class:`SessionStore` adapter.

Sessions are serialized via the pure :meth:`Session.to_dict` / :meth:`Session.from_dict`
codec (see ``domain/models/session.py``) and written atomically (temp file in the destination
directory + ``fsync`` + ``os.replace``), matching the exporter/crash-recovery durability model.
The autosave/recovery file uses the same entity and format but lives in a fixed recovery
location managed automatically. A small ``recent.json`` index tracks recently saved sources.

See ``docs/02-architecture/09-session-management.md`` (sections 3-6).
"""

from __future__ import annotations

import hashlib
import json
import os
import uuid
from pathlib import Path

from importdoctor.domain.errors import SessionError
from importdoctor.domain.models.session import (
    Session,
    SourceRef,
    _source_ref_from_dict,
    _source_ref_to_dict,
)

_RECOVERY_FILENAME = "autosave.iddoc"
_RECENT_FILENAME = "recent.json"
_DEFAULT_RECENT_LIMIT = 15


def compute_sha256(path: str | Path, *, chunk_bytes: int = 1 << 20) -> str:
    """Return the hex SHA-256 of a file, read in bounded chunks (never loads it whole)."""
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        while True:
            block = handle.read(chunk_bytes)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def source_ref_for(path: str | Path, format_id: str, *, with_hash: bool = True) -> SourceRef:
    """Build a :class:`SourceRef` from a file on disk (size, mtime, optional integrity hash)."""
    resolved = Path(path)
    stat = resolved.stat()
    return SourceRef(
        path=str(resolved),
        size_bytes=stat.st_size,
        mtime=stat.st_mtime,
        format=format_id,
        sha256=compute_sha256(resolved) if with_hash else "",
        display_name=resolved.name,
    )


def _atomic_write_json(path: Path, payload: object) -> None:
    """Write ``payload`` as UTF-8 JSON to ``path`` atomically (temp + fsync + replace)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".importdoctor-{uuid.uuid4().hex}.tmp"
    data = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
    committed = False
    try:
        with tmp.open("wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
        committed = True
    finally:
        if not committed:
            tmp.unlink(missing_ok=True)


def _load_session_file(path: Path) -> Session:
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise SessionError(f"Could not read session file: {path}", detail=str(exc)) from exc
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise SessionError(f"Session file is not valid JSON: {path}", detail=str(exc)) from exc
    if not isinstance(parsed, dict):
        raise SessionError(f"Session file must contain a JSON object: {path}")
    return Session.from_dict(parsed)


class FileSessionStore:
    """Filesystem :class:`~importdoctor.domain.ports.SessionStore` implementation.

    Args:
        data_dir: Base directory for the autosave/recovery file and the recent index. Created
            on first write. Explicit ``.iddoc`` saves go to caller-supplied paths, not here.
        recent_limit: Maximum number of entries retained in the recent-sources index.
    """

    def __init__(self, data_dir: str | Path, *, recent_limit: int = _DEFAULT_RECENT_LIMIT) -> None:
        self._data_dir = Path(data_dir)
        self._recent_limit = recent_limit

    @property
    def _recovery_path(self) -> Path:
        return self._data_dir / _RECOVERY_FILENAME

    @property
    def _recent_path(self) -> Path:
        return self._data_dir / _RECENT_FILENAME

    # --- explicit save / load ----------------------------------------------------------------

    def save(self, session: Session, path: str) -> None:
        """Serialize ``session`` to ``path`` atomically and record it in the recent index."""
        _atomic_write_json(Path(path), session.to_dict())
        self._record_recent(session.source_ref)

    def load(self, path: str) -> Session:
        """Deserialize a session from ``path``.

        Raises:
            SessionError: On a missing, corrupt, or too-new session file.
        """
        return _load_session_file(Path(path))

    # --- autosave / crash recovery -----------------------------------------------------------

    def autosave(self, session: Session) -> None:
        """Flush ``session`` to the fixed recovery file in the data dir (atomic)."""
        _atomic_write_json(self._recovery_path, session.to_dict())

    def has_recovery(self) -> bool:
        """True if an autosave file is present (a candidate for the restore prompt)."""
        return self._recovery_path.is_file()

    def load_recovery(self) -> Session | None:
        """Load the recoverable session, or ``None`` if no autosave exists.

        Raises:
            SessionError: If an autosave file exists but is corrupt/too-new.
        """
        if not self._recovery_path.is_file():
            return None
        return _load_session_file(self._recovery_path)

    def clear_recovery(self) -> None:
        """Discard the autosave file (after a clean save/close or a declined restore)."""
        self._recovery_path.unlink(missing_ok=True)

    # --- recent sources ----------------------------------------------------------------------

    def list_recent(self) -> tuple[SourceRef, ...]:
        """Return recently saved sources, most-recent first (empty if none/unreadable)."""
        return tuple(self._read_recent())

    def _read_recent(self) -> list[SourceRef]:
        if not self._recent_path.is_file():
            return []
        try:
            parsed = json.loads(self._recent_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return []  # a damaged recent index is non-fatal; treat as empty
        if not isinstance(parsed, list):
            return []
        refs: list[SourceRef] = []
        for item in parsed:
            if isinstance(item, dict):
                try:
                    refs.append(_source_ref_from_dict(item))
                except (KeyError, TypeError, ValueError):
                    continue  # skip malformed entries defensively
        return refs

    def _record_recent(self, source_ref: SourceRef) -> None:
        entries = [ref for ref in self._read_recent() if ref.path != source_ref.path]
        entries.insert(0, source_ref)
        del entries[self._recent_limit :]
        _atomic_write_json(self._recent_path, [_source_ref_to_dict(ref) for ref in entries])
