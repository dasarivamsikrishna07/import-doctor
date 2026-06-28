"""Tests for the duplicate-detection service."""

from __future__ import annotations

from importdoctor.application.services.duplicate_service import DuplicateService
from importdoctor.infrastructure.duplicates.exact_detector import ExactDuplicateDetector
from tests.fakes.fake_dataset import FakeDataset


def _service() -> DuplicateService:
    return DuplicateService(ExactDuplicateDetector())


def test_detect_reports_groups_and_stats() -> None:
    ds = FakeDataset("email".split(), [["a@x.com"], ["b@x.com"], ["a@x.com"], ["a@x.com"]])
    report = _service().detect(ds, ["email"])
    assert report.stats.total_rows == 4
    assert report.stats.group_count == 1
    assert report.stats.duplicate_rows == 2  # 3 members - 1 survivor
    assert report.groups[0].member_rows == (0, 2, 3)


def test_merge_candidates() -> None:
    ds = FakeDataset(["email"], [["a@x.com"], ["a@x.com"], ["a@x.com"]])
    report = _service().detect(ds, ["email"])
    candidates = _service().merge_candidates(report.groups)
    assert len(candidates) == 1
    assert candidates[0].survivor == 0
    assert candidates[0].dropped_rows == (1, 2)


def test_to_issues_one_per_non_representative() -> None:
    ds = FakeDataset(["email"], [["a@x.com"], ["a@x.com"], ["a@x.com"]])
    report = _service().detect(ds, ["email"])
    issues = _service().to_issues(report.groups)
    assert len(issues) == 2  # rows 1 and 2
    assert {i.location.row for i in issues} == {1, 2}
    assert all(i.rule_id == "uniqueness.duplicate_key" for i in issues)


def test_clean_dataset_has_no_groups() -> None:
    ds = FakeDataset(["email"], [["a@x.com"], ["b@x.com"]])
    report = _service().detect(ds, ["email"])
    assert report.groups == ()
    assert report.stats.duplicate_rows == 0
