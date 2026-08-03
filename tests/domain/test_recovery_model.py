"""Round-trip and guard tests for :class:`JournalRecord` / :class:`JournalReadResult`."""

from __future__ import annotations

import pytest

from importdoctor.domain.models.fix import CellEdit, FixType
from importdoctor.domain.models.issue import CellRef
from importdoctor.domain.models.recovery import (
    RECOVERY_FORMAT_VERSION,
    JournalReadResult,
    JournalRecord,
)


def _record(seq: int = 1) -> JournalRecord:
    return JournalRecord(
        seq=seq,
        label="Trim whitespace (2 cells)",
        edits=(
            CellEdit(CellRef(0, "name"), " a ", "a", FixType.TRIM),
            CellEdit(CellRef(1, "name"), " b ", "b", FixType.TRIM),
        ),
        rule_id="whitespace.trim",
    )


def test_round_trip_preserves_record() -> None:
    original = _record(seq=7)
    assert JournalRecord.from_dict(original.to_dict()) == original


def test_to_dict_embeds_version_and_counts() -> None:
    data = _record().to_dict()
    assert data["format_version"] == RECOVERY_FORMAT_VERSION
    assert data["op_count"] == 2


def test_round_trip_manual_edit_without_rule_id() -> None:
    record = JournalRecord(seq=1, label="Edit cell", edits=(), rule_id=None)
    assert JournalRecord.from_dict(record.to_dict()) == record


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("seq", "one"),
        ("seq", True),
        ("label", 5),
        ("rule_id", 9),
        ("ops", "not-a-list"),
    ],
)
def test_from_dict_rejects_wrong_types(key: str, value: object) -> None:
    data = _record().to_dict()
    data[key] = value
    with pytest.raises((TypeError, ValueError)):
        JournalRecord.from_dict(data)


def test_from_dict_rejects_non_object_op() -> None:
    data = _record().to_dict()
    data["ops"] = ["not-an-object"]
    with pytest.raises(TypeError):
        JournalRecord.from_dict(data)


def test_read_result_recovered_count() -> None:
    result = JournalReadResult(records=(_record(1), _record(2)), partial=True)
    assert result.recovered_count == 2
    assert result.partial is True
