"""Tests for NormalizationService (schema-driven detection, safe fills, header renames)."""

from __future__ import annotations

from importdoctor.application.services.normalization_service import NormalizationService
from importdoctor.domain.models.column import ColumnType
from importdoctor.domain.models.schema import ColumnSchema, HeaderMapping, Schema
from tests.fakes.fake_dataset import FakeDataset


def _schema(*columns: ColumnSchema) -> Schema:
    return Schema(schema_id="t", name="T", version=1, columns=columns)


def _identity_mapping(names: list[str]) -> HeaderMapping:
    return HeaderMapping("t", tuple((n, n) for n in names), (), ())


def test_detect_email_normalization() -> None:
    svc = NormalizationService()
    schema = _schema(ColumnSchema("Email", ColumnType.EMAIL, required=True))
    ds = FakeDataset(["Email"], [["A@B.COM"], ["c@d.com"]])
    issues = svc.detect(ds, schema, _identity_mapping(["Email"]))
    assert [i.rule_id for i in issues] == ["normalize.email"]  # only the dirty row 0
    assert issues[0].location.row == 0


def test_detect_number_and_currency_and_string() -> None:
    svc = NormalizationService()
    schema = _schema(
        ColumnSchema("Price", ColumnType.DECIMAL),
        ColumnSchema("Name", ColumnType.STRING),
    )
    ds = FakeDataset(["Price", "Name"], [["$1,234.56", "JOHN SMITH"], ["10", "Ada"]])
    rule_ids = {i.rule_id for i in svc.detect(ds, schema, _identity_mapping(["Price", "Name"]))}
    assert "normalize.currency" in rule_ids  # $1,234.56
    assert "normalize.case" in rule_ids  # JOHN SMITH


def test_detect_abstains_when_clean_or_ambiguous() -> None:
    svc = NormalizationService()
    schema = _schema(ColumnSchema("When", ColumnType.DATE))
    ds = FakeDataset(["When"], [["2024-01-02"], ["01/02/2024"]])  # clean + ambiguous
    assert svc.detect(ds, schema, _identity_mapping(["When"])) == []


def test_fill_required_defaults_only_with_default() -> None:
    svc = NormalizationService()
    schema = _schema(ColumnSchema("Country", ColumnType.STRING, required=True, default="US"))
    ds = FakeDataset(["Country"], [[""], ["CA"], [None]])
    fixes = svc.fill_required_defaults(ds, schema, _identity_mapping(["Country"]))
    assert [(f.location.row, f.new_value) for f in fixes] == [(0, "US"), (2, "US")]


def test_fill_required_defaults_skips_when_no_default() -> None:
    svc = NormalizationService()
    schema = _schema(ColumnSchema("Email", ColumnType.EMAIL, required=True))  # no default
    ds = FakeDataset(["Email"], [[""]])
    assert svc.fill_required_defaults(ds, schema, _identity_mapping(["Email"])) == []


def test_detect_skips_unmapped_and_typeless_and_empty() -> None:
    svc = NormalizationService()
    schema = _schema(
        ColumnSchema("Email", ColumnType.EMAIL),  # will be unmapped
        ColumnSchema("Stage", ColumnType.ENUM),  # no normalizer for ENUM
        ColumnSchema("Name", ColumnType.STRING),  # mapped, but only empty cells
    )
    ds = FakeDataset(["Stage", "Name"], [["lead", ""], ["customer", None]])
    mapping = HeaderMapping("t", (("Stage", "Stage"), ("Name", "Name")), (), ("Email",))
    assert svc.detect(ds, schema, mapping) == []  # nothing to normalize


def test_fill_required_defaults_skips_unmapped_column() -> None:
    svc = NormalizationService()
    schema = _schema(ColumnSchema("Country", ColumnType.STRING, required=True, default="US"))
    ds = FakeDataset(["Other"], [[""]])
    mapping = HeaderMapping("t", (), ("Other",), ("Country",))  # Country unmapped
    assert svc.fill_required_defaults(ds, schema, mapping) == []


def test_normalize_headers() -> None:
    svc = NormalizationService()
    mapping = svc.normalize_headers(["first_name", "email_address", "clean"])
    assert dict(mapping.pairs) == {
        "first_name": "First Name",
        "email_address": "Email Address",
        "clean": "Clean",
    }


def test_normalize_headers_collision_keeps_original() -> None:
    svc = NormalizationService()
    # "First Name" and "first_name" both canonicalize to "First Name" -> second keeps its original
    mapping = svc.normalize_headers(["First Name", "first_name"])
    assert dict(mapping.pairs) == {"First Name": "First Name", "first_name": "first_name"}
