"""Session aggregate and its parts.

A ``Session`` captures everything needed to reproduce a working state and is the one
substantially mutable domain aggregate (its fix journal grows as commands are committed).
It is serializable for save/restore and write-ahead crash recovery. See
``docs/02-architecture/02-domain-model.md`` §14, ``docs/02-architecture/09-session-management.md``,
and ``docs/02-architecture/08-crash-recovery.md``.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from enum import Enum

from importdoctor.domain.models.fix import CellEdit
from importdoctor.domain.models.schema import Schema


class BadRowPolicy(Enum):
    """What to do with a row a parser cannot read cleanly."""

    SKIP = "skip"
    RECORD_ISSUE = "record_issue"
    FAIL = "fail"


@dataclass(frozen=True, slots=True)
class SourceRef:
    """A reference to the source file — not its contents.

    The source is never mutated; this records how to re-open it and detect staleness.
    """

    path: str
    size_bytes: int
    mtime: float
    format: str


@dataclass(frozen=True, slots=True)
class ParseOptions:
    """Parse settings captured for reproducibility (persisted into the Session).

    Fields are nullable where "auto" is meaningful; resolved values are echoed back in
    ``ParseResult.effective_options``. Grown incrementally per the hybrid plan — CSV/TSV
    fields are present now; spreadsheet/JSON/XML-specific options are added with those
    parsers. See ``docs/03-engine/09-parsers.md`` §3.
    """

    # --- common ---
    format_id: str | None = None
    encoding: str | None = None
    chunk_rows: int = 65_536
    sample_rows: int = 1_000
    type_inference: bool = True
    on_bad_row: BadRowPolicy = BadRowPolicy.RECORD_ISSUE
    trim_whitespace: bool = False
    treat_as_text_columns: tuple[str, ...] = ()

    # --- delimited (CSV/TSV) ---
    delimiter: str | None = None
    quote_char: str = '"'
    escape_char: str | None = None
    doublequote: bool = True
    has_header: bool | None = None
    header_row_index: int = 0
    skip_rows: int = 0
    skip_blank_lines: bool = True
    null_tokens: tuple[str, ...] = ("", "NA", "N/A", "null", "NULL")
    line_terminator: str | None = None
    comment_prefix: str | None = None

    # --- reserved for later formats (sheet/record path) ---
    sheet: str | int | None = None
    record_path: str | None = None
    extra: Mapping[str, object] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ViewState:
    """Persisted UI view state. Pure data; the UI applies it."""

    filters: tuple[str, ...] = ()
    sort_column: str | None = None
    sort_descending: bool = False
    column_order: tuple[str, ...] = ()


@dataclass(slots=True)
class Session:
    """The working-state aggregate.

    Mutable: ``fix_journal`` is append-only at commit time and is the source of truth
    replayed during crash recovery. Serializable to JSON (``schema_version`` guards format
    evolution).
    """

    session_id: str
    source_ref: SourceRef
    parse_options: ParseOptions
    active_schema: Schema | None = None
    active_profile: str | None = None
    fix_journal: list[CellEdit] = field(default_factory=list)
    view_state: ViewState = field(default_factory=ViewState)
    schema_version: int = 1

    def record(self, edits: Iterable[CellEdit]) -> None:
        """Append committed edits to the journal (called on each committed transaction)."""
        self.fix_journal.extend(edits)
