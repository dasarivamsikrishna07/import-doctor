"""Session aggregate and its parts.

A ``Session`` captures everything needed to reproduce a working state and is the one
substantially mutable domain aggregate (its fix journal grows as commands are committed).
It is serializable for save/restore and write-ahead crash recovery. See
``docs/02-architecture/02-domain-model.md`` §14, ``docs/02-architecture/09-session-management.md``,
and ``docs/02-architecture/08-crash-recovery.md``.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, fields, replace
from enum import Enum
from typing import Any

from importdoctor.domain.errors import SessionError
from importdoctor.domain.models.fix import CellEdit, FixType
from importdoctor.domain.models.issue import CellRef
from importdoctor.domain.models.schema import Schema

SESSION_FORMAT_VERSION = 1
"""On-disk format version for the serialized :class:`Session` (`.iddoc`).

Bumped only on a breaking change to the JSON shape. A file whose ``format_version`` exceeds
this constant is refused on load (saved by a newer app); additive optional fields are read
defensively and do not bump the version. See
``docs/02-architecture/09-session-management.md`` §9.
"""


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
    sha256: str = ""
    display_name: str = ""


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

    def to_dict(self) -> dict[str, object]:
        """Serialize to a JSON-safe dict (see module ``_*_to_dict`` helpers).

        The result embeds ``format_version`` (:data:`SESSION_FORMAT_VERSION`) and references —
        never the source data, issues, or health score (all recomputed on restore).
        """
        return {
            "format_version": SESSION_FORMAT_VERSION,
            "session_id": self.session_id,
            "source_ref": _source_ref_to_dict(self.source_ref),
            "parse_options": _parse_options_to_dict(self.parse_options),
            "active_schema": self.active_schema.to_dict() if self.active_schema else None,
            "active_profile": self.active_profile,
            "fix_journal": [_cell_edit_to_dict(e) for e in self.fix_journal],
            "view_state": _view_state_to_dict(self.view_state),
            "schema_version": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> Session:
        """Reconstruct a :class:`Session` from :meth:`to_dict` output.

        Raises:
            SessionError: If the payload is malformed or was written by a newer format version.
        """
        version = data.get("format_version")
        if not isinstance(version, int):
            raise SessionError("Session file is missing a valid 'format_version'.")
        if version > SESSION_FORMAT_VERSION:
            raise SessionError(
                f"Session was saved by a newer version (format_version={version}; "
                f"this build supports up to {SESSION_FORMAT_VERSION}).",
            )
        try:
            schema_data = data.get("active_schema")
            return cls(
                session_id=_require_str(data, "session_id"),
                source_ref=_source_ref_from_dict(_require_mapping(data, "source_ref")),
                parse_options=_parse_options_from_dict(_require_mapping(data, "parse_options")),
                active_schema=(
                    Schema.from_dict(schema_data) if isinstance(schema_data, Mapping) else None
                ),
                active_profile=_optional_str(data.get("active_profile")),
                fix_journal=[
                    _cell_edit_from_dict(_as_mapping(e))
                    for e in _as_sequence(data.get("fix_journal", []))
                ],
                view_state=_view_state_from_dict(_require_mapping(data, "view_state")),
                schema_version=_as_int(data.get("schema_version", 1)),
            )
        except SessionError:  # pragma: no cover - defensive: preserve a nested SessionError as-is
            raise
        except (KeyError, TypeError, ValueError) as exc:
            raise SessionError(f"Malformed session data: {exc}") from exc


# --- serialization helpers (pure; shared by the file store and crash-recovery journal) -------


def _source_ref_to_dict(ref: SourceRef) -> dict[str, object]:
    return {
        "path": ref.path,
        "size_bytes": ref.size_bytes,
        "mtime": ref.mtime,
        "format": ref.format,
        "sha256": ref.sha256,
        "display_name": ref.display_name,
    }


def _source_ref_from_dict(data: Mapping[str, object]) -> SourceRef:
    return SourceRef(
        path=_require_str(data, "path"),
        size_bytes=_as_int(data["size_bytes"]),
        mtime=float(_as_number(data["mtime"])),
        format=_require_str(data, "format"),
        sha256=_optional_str(data.get("sha256")) or "",
        display_name=_optional_str(data.get("display_name")) or "",
    )


def _parse_options_to_dict(options: ParseOptions) -> dict[str, object]:
    out: dict[str, object] = {}
    for f in fields(options):
        value = getattr(options, f.name)
        if isinstance(value, Enum):
            out[f.name] = value.value
        elif isinstance(value, tuple):
            out[f.name] = list(value)
        elif isinstance(value, Mapping):
            out[f.name] = dict(value)
        else:
            out[f.name] = value
    return out


_PARSE_OPTION_TUPLES = frozenset({"treat_as_text_columns", "null_tokens"})


def _parse_options_from_dict(data: Mapping[str, object]) -> ParseOptions:
    kwargs: dict[str, Any] = {}
    for f in fields(ParseOptions):
        if f.name not in data:
            continue  # forward-compatible: unknown/removed fields fall back to defaults
        value = data[f.name]
        if f.name == "on_bad_row":
            kwargs[f.name] = BadRowPolicy(value)
        elif f.name in _PARSE_OPTION_TUPLES:
            kwargs[f.name] = tuple(_as_sequence(value))
        elif f.name == "extra":
            kwargs[f.name] = dict(_as_mapping(value))
        else:
            kwargs[f.name] = value
    # ``replace`` accepts loosely-typed kwargs (values are already validated JSON scalars).
    return replace(ParseOptions(), **kwargs)


def _view_state_to_dict(state: ViewState) -> dict[str, object]:
    return {
        "filters": list(state.filters),
        "sort_column": state.sort_column,
        "sort_descending": state.sort_descending,
        "column_order": list(state.column_order),
    }


def _view_state_from_dict(data: Mapping[str, object]) -> ViewState:
    return ViewState(
        filters=tuple(_as_str_sequence(data.get("filters", []))),
        sort_column=_optional_str(data.get("sort_column")),
        sort_descending=bool(data.get("sort_descending", False)),
        column_order=tuple(_as_str_sequence(data.get("column_order", []))),
    )


def _cell_edit_to_dict(edit: CellEdit) -> dict[str, object]:
    return {
        "row": edit.ref.row,
        "column": edit.ref.column,
        "old_value": edit.old_value,
        "new_value": edit.new_value,
        "fix_type": edit.fix_type.value,
    }


def _cell_edit_from_dict(data: Mapping[str, object]) -> CellEdit:
    return CellEdit(
        ref=CellRef(row=_as_int(data["row"]), column=_require_str(data, "column")),
        old_value=_as_cell_value(data.get("old_value")),
        new_value=_as_cell_value(data.get("new_value")),
        fix_type=FixType(data["fix_type"]),
    )


# --- small typed coercers (keep from_dict readable under mypy --strict) ----------------------


def _require_str(data: Mapping[str, object], key: str) -> str:
    value = data[key]
    if not isinstance(value, str):
        raise TypeError(f"'{key}' must be a string, got {type(value).__name__}")
    return value


def _optional_str(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise TypeError(f"expected string or null, got {type(value).__name__}")
    return value


def _require_mapping(data: Mapping[str, object], key: str) -> Mapping[str, object]:
    return _as_mapping(data[key])


def _as_mapping(value: object) -> Mapping[str, object]:
    if not isinstance(value, Mapping):
        raise TypeError(f"expected an object, got {type(value).__name__}")
    return value


def _as_sequence(value: object) -> list[object]:
    if not isinstance(value, list):
        raise TypeError(f"expected an array, got {type(value).__name__}")
    return value


def _as_str_sequence(value: object) -> list[str]:
    return [str(item) for item in _as_sequence(value)]


def _as_int(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"expected an integer, got {type(value).__name__}")
    return value


def _as_number(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"expected a number, got {type(value).__name__}")
    return float(value)


def _as_cell_value(value: object) -> str | int | float | bool | None:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    raise TypeError(f"cell value must be a scalar or null, got {type(value).__name__}")
