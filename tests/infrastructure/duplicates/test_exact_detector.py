"""Tests for the exact duplicate detector."""

from __future__ import annotations

import pytest

from importdoctor.domain.errors import OperationCancelled
from importdoctor.domain.models.duplicates import MatchKind, RepresentativeStrategy
from importdoctor.infrastructure.duplicates.exact_detector import ExactDuplicateDetector
from tests.fakes.fake_dataset import FakeDataset
from tests.fakes.fake_ports import AlwaysCancel, NeverCancel


def _detector() -> ExactDuplicateDetector:
    return ExactDuplicateDetector()


def test_no_duplicates_returns_empty() -> None:
    ds = FakeDataset(["email"], [["a@x.com"], ["b@x.com"], ["c@x.com"]])
    assert _detector().detect(ds, ["email"], NeverCancel()) == []


def test_exact_duplicates_grouped() -> None:
    ds = FakeDataset(["email"], [["a@x.com"], ["b@x.com"], ["a@x.com"]])
    groups = _detector().detect(ds, ["email"], NeverCancel())
    assert len(groups) == 1
    group = groups[0]
    assert group.kind is MatchKind.EXACT
    assert group.member_rows == (0, 2)
    assert group.representative == 0
    assert group.confidence == 1.0
    assert group.key_columns == ("email",)


def test_normalization_makes_rows_match() -> None:
    # Casefold + trim collapse "A@X.com " and "a@x.com" into one group.
    ds = FakeDataset(["email"], [["a@x.com"], ["A@X.com "]])
    groups = _detector().detect(ds, ["email"], NeverCancel())
    assert len(groups) == 1
    assert groups[0].member_rows == (0, 1)


def test_composite_key_over_multiple_columns() -> None:
    ds = FakeDataset(
        ["first", "last"],
        [["alice", "smith"], ["alice", "jones"], ["alice", "smith"]],
    )
    groups = _detector().detect(ds, ["first", "last"], NeverCancel())
    assert [g.member_rows for g in groups] == [(0, 2)]


def test_all_columns_when_no_keys_given() -> None:
    ds = FakeDataset(["a", "b"], [[1, 2], [1, 2], [1, 3]])
    groups = _detector().detect(ds, [], NeverCancel())
    assert [g.member_rows for g in groups] == [(0, 1)]


@pytest.mark.parametrize(
    ("strategy", "expected"),
    [
        (RepresentativeStrategy.FIRST, 0),
        (RepresentativeStrategy.LAST, 2),
    ],
)
def test_representative_first_last(strategy: RepresentativeStrategy, expected: int) -> None:
    ds = FakeDataset(["email"], [["a@x.com"], ["b@x.com"], ["a@x.com"]])
    groups = _detector().detect(ds, ["email"], NeverCancel(), representative=strategy)
    assert groups[0].representative == expected


def test_representative_most_complete() -> None:
    # Rows 0 and 2 share key "k"; row 2 has more non-empty cells -> survivor.
    ds = FakeDataset(["key", "extra"], [["k", ""], ["other", "x"], ["k", "filled"]])
    groups = _detector().detect(
        ds, ["key"], NeverCancel(), representative=RepresentativeStrategy.MOST_COMPLETE
    )
    assert groups[0].representative == 2


def test_representative_longest() -> None:
    ds = FakeDataset(["key", "extra"], [["k", "ab"], ["k", "abcd"]])
    groups = _detector().detect(
        ds, ["key"], NeverCancel(), representative=RepresentativeStrategy.LONGEST
    )
    assert groups[0].representative == 1


def test_group_id_is_deterministic() -> None:
    ds = FakeDataset(["email"], [["a@x.com"], ["a@x.com"]])
    g1 = _detector().detect(ds, ["email"], NeverCancel())[0]
    g2 = _detector().detect(ds, ["email"], NeverCancel())[0]
    assert g1.group_id == g2.group_id


def test_cancellation_raises() -> None:
    ds = FakeDataset(["email"], [["a@x.com"], ["a@x.com"]])
    with pytest.raises(OperationCancelled):
        _detector().detect(ds, ["email"], AlwaysCancel())
