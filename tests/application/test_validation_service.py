"""Tests for the validation service (registry + engine integration)."""

from __future__ import annotations

from importdoctor.application.services.validation_service import ValidationService
from importdoctor.infrastructure.registry import build_default_registry
from tests.fakes.fake_dataset import FakeDataset


def test_validate_finds_whitespace_issue() -> None:
    service = ValidationService(build_default_registry())
    ds = FakeDataset(["name"], [["alice "], ["bob"]])
    report = service.validate(ds)
    rule_ids = {issue.rule_id for issue in report.issues}
    assert "whitespace.trim" in rule_ids
    assert any(r.rule_id == "whitespace.trim" for r in report.rule_results)


def test_validate_with_required_columns_param() -> None:
    service = ValidationService(build_default_registry())
    ds = FakeDataset(["email"], [[""], ["a@b.com"]])
    report = service.validate(
        ds,
        params_by_rule={"completeness.required-field": {"required_columns": ("email",)}},
    )
    assert any(issue.rule_id == "completeness.required-field" for issue in report.issues)


def test_validate_clean_data_has_no_issues() -> None:
    service = ValidationService(build_default_registry())
    ds = FakeDataset(["name"], [["alice"], ["bob"]])
    report = service.validate(ds)
    assert report.issues == ()
