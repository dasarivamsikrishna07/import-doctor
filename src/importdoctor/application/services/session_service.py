"""Session use case: capture working state, save/open ``.iddoc`` files, and restore.

Qt-free. Orchestrates the :class:`SessionStore` port (persistence) and :class:`ImportService`
(re-parse) around the live working state. A session stores *references and a fix journal*, never
the source data or derived issues/health — restore re-parses the source and replays the journal,
reproducing the exact state deterministically (ADR-001).

Because the source file lives outside the application layer, integrity verification is delegated
to an injected ``source_hasher`` (wired to the infrastructure SHA-256 helper at composition).

See ``docs/02-architecture/09-session-management.md`` §3/§5.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Callable, Sequence

from importdoctor.application.services.import_service import ImportService
from importdoctor.domain.errors import SessionError
from importdoctor.domain.models.fix import CellEdit
from importdoctor.domain.models.parsing import ParseResult
from importdoctor.domain.models.schema import Schema
from importdoctor.domain.models.session import (
    ParseOptions,
    Session,
    SourceRef,
    ViewState,
)
from importdoctor.domain.ports import (
    CancellationToken,
    ProgressFn,
    SessionStore,
)


class SessionService:
    """Captures, persists, and restores :class:`Session` working state.

    Args:
        store: Persistence port (JSON file store + autosave/recovery).
        import_service: Used by :meth:`restore` to re-parse the source.
        source_hasher: Optional ``path -> hex sha256`` callable used to detect a changed source
            on restore. When absent, integrity is not verified (parser errors still surface).
    """

    def __init__(
        self,
        store: SessionStore,
        import_service: ImportService,
        source_hasher: Callable[[str], str] | None = None,
    ) -> None:
        self._store = store
        self._import = import_service
        self._hasher = source_hasher

    # --- capture / save / open ---------------------------------------------------------------

    def capture(
        self,
        source_ref: SourceRef,
        parse_options: ParseOptions,
        fix_journal: Sequence[CellEdit] = (),
        *,
        session_id: str | None = None,
        active_schema: Schema | None = None,
        active_profile: str | None = None,
        view_state: ViewState | None = None,
    ) -> Session:
        """Project the current working state into a persistable :class:`Session`.

        Only committed edits belong in ``fix_journal``; provisional staging is not persisted.
        """
        return Session(
            session_id=session_id or uuid.uuid4().hex,
            source_ref=source_ref,
            parse_options=parse_options,
            active_schema=active_schema,
            active_profile=active_profile,
            fix_journal=list(fix_journal),
            view_state=view_state or ViewState(),
        )

    def describe_source(self, path: str, format_id: str, *, with_hash: bool = True) -> SourceRef:
        """Build a :class:`SourceRef` for ``path`` (size/mtime + optional integrity hash).

        ``with_hash=False`` skips the (potentially expensive) SHA-256 — used for the crash-recovery
        baseline written on every open, where hashing on the UI thread would stall large files.
        """
        stat = os.stat(path)
        hasher = self._hasher if with_hash else None
        return SourceRef(
            path=str(path),
            size_bytes=stat.st_size,
            mtime=stat.st_mtime,
            format=format_id,
            sha256=hasher(path) if hasher is not None else "",
            display_name=os.path.basename(path),
        )

    def save(self, session: Session, path: str) -> None:
        """Write ``session`` to a user-chosen ``.iddoc`` path (atomic) and record it as recent."""
        self._store.save(session, path)

    def open(self, path: str) -> Session:
        """Load a session from an ``.iddoc`` file.

        Raises:
            SessionError: On a missing, corrupt, or too-new session file.
        """
        return self._store.load(path)

    def recent(self) -> tuple[SourceRef, ...]:
        """Recently saved sources, most-recent first."""
        return self._store.list_recent()

    # --- restore -----------------------------------------------------------------------------

    def restore(
        self,
        session: Session,
        *,
        cancel: CancellationToken | None = None,
        on_progress: ProgressFn | None = None,
        verify_source: bool = True,
    ) -> ParseResult:
        """Re-parse the source and replay the fix journal, reproducing the saved state.

        The returned :class:`ParseResult` carries a dataset with every committed edit re-applied
        to its staging overlay. Callers recompute issues/health from it (not stored — ADR-001).

        Raises:
            SessionError: If ``verify_source`` is set and the source hash no longer matches.
        """
        ref = session.source_ref
        if verify_source and ref.sha256 and self._hasher is not None:
            current = self._hasher(ref.path)
            if current != ref.sha256:
                raise SessionError(
                    f"'{ref.display_name or ref.path}' has changed since the session was saved.",
                    detail=f"expected sha256={ref.sha256}, found {current}",
                )
        result = self._import.open(ref.path, session.parse_options, cancel, on_progress)
        for edit in session.fix_journal:
            result.dataset.set(edit.ref.row, edit.ref.column, edit.new_value)
        return result

    # --- autosave / crash recovery -----------------------------------------------------------

    def autosave(self, session: Session) -> None:
        """Flush ``session`` to the recovery file (write-ahead durability)."""
        self._store.autosave(session)

    def has_recovery(self) -> bool:
        """True if a recoverable autosave from an abnormal exit is present."""
        return self._store.has_recovery()

    def load_recovery(self) -> Session | None:
        """Load the recoverable session for the restore prompt, if any."""
        return self._store.load_recovery()

    def clear_recovery(self) -> None:
        """Discard the autosave after a clean save/close or a declined restore."""
        self._store.clear_recovery()
