"""Tests for the typed domain exception hierarchy."""

from __future__ import annotations

import pytest

from importdoctor.domain.errors import (
    ExportError,
    FixError,
    ImportDoctorError,
    OperationCancelled,
    ParseError,
    PluginError,
    SchemaError,
    SessionError,
    UnsupportedFormatError,
    ValidationError,
)

_SUBCLASSES = [
    ParseError,
    UnsupportedFormatError,
    ValidationError,
    SchemaError,
    FixError,
    ExportError,
    PluginError,
    SessionError,
    OperationCancelled,
]


def test_base_carries_user_message_and_detail() -> None:
    err = ImportDoctorError("Something went wrong", detail="trace-only detail")
    assert err.user_message == "Something went wrong"
    assert err.detail == "trace-only detail"
    assert str(err) == "Something went wrong"


def test_detail_defaults_to_none() -> None:
    assert ImportDoctorError("x").detail is None


@pytest.mark.parametrize("error_cls", _SUBCLASSES)
def test_all_subclasses_inherit_base(error_cls: type[ImportDoctorError]) -> None:
    err = error_cls("user message")
    assert isinstance(err, ImportDoctorError)
    assert err.user_message == "user message"
