"""Round-trip and guard tests for :meth:`Session.to_dict` / :meth:`Session.from_dict`."""

from __future__ import annotations

import pytest

from importdoctor.domain.errors import SessionError
from importdoctor.domain.models.column import ColumnType
from importdoctor.domain.models.fix import CellEdit, FixType
from importdoctor.domain.models.issue import CellRef
from importdoctor.domain.models.schema import ColumnSchema, Schema
from importdoctor.domain.models.session import (
    SESSION_FORMAT_VERSION,
    BadRowPolicy,
    ParseOptions,
    Session,
    SourceRef,
    ViewState,
)


def _full_session() -> Session:
    return Session(
        session_id="ws-123",
        source_ref=SourceRef(
            path="/data/payroll.csv",
            size_bytes=2048,
            mtime=1750000000.5,
            format="csv",
            sha256="abc123",
            display_name="payroll.csv",
        ),
        parse_options=ParseOptions(
            format_id="csv",
            encoding="utf-8",
            delimiter=",",
            has_header=True,
            on_bad_row=BadRowPolicy.SKIP,
            treat_as_text_columns=("employee_id",),
            null_tokens=("", "NA"),
            sheet="Sheet1",
            extra={"foo": "bar"},
        ),
        active_schema=Schema(
            schema_id="payroll",
            name="Payroll",
            version=1,
            columns=(ColumnSchema(name="salary", type=ColumnType.FLOAT),),
        ),
        active_profile="strict",
        fix_journal=[
            CellEdit(
                ref=CellRef(row=3, column="name"),
                old_value=" alice ",
                new_value="alice",
                fix_type=FixType.TRIM,
            ),
            CellEdit(
                ref=CellRef(row=4, column="salary"),
                old_value=None,
                new_value=1000,
                fix_type=FixType.FILL,
            ),
        ],
        view_state=ViewState(
            filters=("severity:error",),
            sort_column="salary",
            sort_descending=True,
            column_order=("name", "salary"),
        ),
    )


def test_round_trip_preserves_everything() -> None:
    original = _full_session()
    restored = Session.from_dict(original.to_dict())
    assert restored == original


def test_to_dict_embeds_format_version() -> None:
    data = _full_session().to_dict()
    assert data["format_version"] == SESSION_FORMAT_VERSION


def test_round_trip_minimal_session() -> None:
    session = Session(
        session_id="ws-min",
        source_ref=SourceRef(path="/x.csv", size_bytes=1, mtime=0.0, format="csv"),
        parse_options=ParseOptions(),
    )
    restored = Session.from_dict(session.to_dict())
    assert restored == session
    assert restored.active_schema is None
    assert restored.fix_journal == []


def test_from_dict_rejects_newer_format_version() -> None:
    data = _full_session().to_dict()
    data["format_version"] = SESSION_FORMAT_VERSION + 1
    with pytest.raises(SessionError, match="newer version"):
        Session.from_dict(data)


def test_from_dict_rejects_missing_format_version() -> None:
    data = _full_session().to_dict()
    del data["format_version"]
    with pytest.raises(SessionError, match="format_version"):
        Session.from_dict(data)


def test_from_dict_rejects_malformed_payload() -> None:
    data = _full_session().to_dict()
    data["source_ref"] = "not-an-object"
    with pytest.raises(SessionError, match="Malformed"):
        Session.from_dict(data)


def test_from_dict_ignores_unknown_parse_option_fields() -> None:
    data = _full_session().to_dict()
    assert isinstance(data["parse_options"], dict)
    data["parse_options"]["some_future_option"] = 99
    restored = Session.from_dict(data)
    assert restored.parse_options.on_bad_row is BadRowPolicy.SKIP


def test_from_dict_rejects_non_scalar_cell_value() -> None:
    data = _full_session().to_dict()
    journal = data["fix_journal"]
    assert isinstance(journal, list)
    journal[0]["new_value"] = {"nested": "object"}
    with pytest.raises(SessionError, match="Malformed"):
        Session.from_dict(data)


def test_record_appends_to_journal() -> None:
    session = Session(
        session_id="ws-rec",
        source_ref=SourceRef(path="/x.csv", size_bytes=1, mtime=0.0, format="csv"),
        parse_options=ParseOptions(),
    )
    edit = CellEdit(CellRef(0, "name"), "a", "b", FixType.EDIT)
    session.record([edit])
    session.record([edit])
    assert session.fix_journal == [edit, edit]


def test_from_dict_uses_defaults_for_absent_parse_option_fields() -> None:
    data = _full_session().to_dict()
    # Drop a known field entirely -> the coercion loop skips it and the default applies.
    assert isinstance(data["parse_options"], dict)
    del data["parse_options"]["chunk_rows"]
    restored = Session.from_dict(data)
    assert restored.parse_options.chunk_rows == ParseOptions().chunk_rows


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d.__setitem__("session_id", 123),  # _require_str
        lambda d: d.__setitem__("active_profile", 5),  # _optional_str
        lambda d: d.__setitem__("fix_journal", "not-a-list"),  # _as_sequence
        lambda d: d["source_ref"].__setitem__("size_bytes", "big"),  # _as_int
        lambda d: d["source_ref"].__setitem__("mtime", "soon"),  # _as_number
        lambda d: d["fix_journal"][0].__setitem__("row", "zero"),  # _as_int (nested)
    ],
)
def test_from_dict_rejects_wrong_scalar_types(mutate: object) -> None:
    data = _full_session().to_dict()
    mutate(data)  # type: ignore[operator]
    with pytest.raises(SessionError, match="Malformed"):
        Session.from_dict(data)
