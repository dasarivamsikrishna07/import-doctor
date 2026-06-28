"""Tests for the schema validation service."""

from __future__ import annotations

from importdoctor.application.services.schema_service import SchemaService
from importdoctor.domain.models.column import ColumnType
from importdoctor.domain.models.schema import ColumnSchema, Constraints, Schema
from importdoctor.domain.ports import SchemaValidator
from tests.fakes.fake_dataset import FakeDataset


def _schema(
    *columns: ColumnSchema, allow_extra: bool = True, primary_key: tuple[str, ...] = ()
) -> Schema:
    return Schema(
        schema_id="s",
        name="s",
        version=1,
        columns=columns,
        allow_extra_columns=allow_extra,
        primary_key=primary_key,
    )


def test_service_satisfies_port() -> None:
    assert isinstance(SchemaService(), SchemaValidator)


def test_header_mapping_exact_alias_normalized() -> None:
    schema = _schema(
        ColumnSchema(name="email", aliases=("e-mail",)),
        ColumnSchema(name="employee_id"),
    )
    mapping = SchemaService().map_headers(["E-Mail", "Employee ID"], schema)
    pairs = dict(mapping.pairs)
    assert pairs["E-Mail"] == "email"  # alias (case-insensitive)
    assert pairs["Employee ID"] == "employee_id"  # normalized


def test_required_missing_value_issue() -> None:
    schema = _schema(ColumnSchema(name="email", required=True))
    ds = FakeDataset(["email"], [["a@x.com"], [""]])
    report = SchemaService().validate_report(ds, schema)
    assert any(
        i.rule_id == "completeness.required_missing" and i.location.row == 1 for i in report.issues
    )


def test_missing_required_column_is_structural() -> None:
    schema = _schema(ColumnSchema(name="email", required=True))
    ds = FakeDataset(["name"], [["alice"]])
    report = SchemaService().validate_report(ds, schema)
    assert any(i.rule_id == "structure.header_mismatch" for i in report.issues)


def test_extra_column_rejected_when_not_allowed() -> None:
    schema = _schema(ColumnSchema(name="a"), allow_extra=False)
    ds = FakeDataset(["a", "b"], [[1, 2]])
    report = SchemaService().validate_report(ds, schema)
    assert any(
        i.rule_id == "structure.header_mismatch" and i.location.column == "b" for i in report.issues
    )


def test_regex_and_enum_and_range_constraints() -> None:
    schema = _schema(
        ColumnSchema(name="code", constraints=Constraints(regex=r"^[A-Z]{2}$")),
        ColumnSchema(
            name="dept", type=ColumnType.ENUM, constraints=Constraints(enum=("HR", "FIN"))
        ),
        ColumnSchema(name="age", type=ColumnType.INTEGER, constraints=Constraints(min=0, max=120)),
    )
    ds = FakeDataset(["code", "dept", "age"], [["AB", "HR", "30"], ["abc", "XX", "200"]])
    issues = {i.rule_id for i in SchemaService().validate_report(ds, schema).issues}
    assert "validity.regex_constraint" in issues
    assert "validity.enum_allowed_values" in issues
    assert "validity.range_min_max" in issues


def test_float_range_constraint() -> None:
    schema = _schema(
        ColumnSchema(name="score", type=ColumnType.FLOAT, constraints=Constraints(min=0.5, max=9.5))
    )
    ds = FakeDataset(["score"], [["0.1"], ["5.0"]])
    issues = [
        i
        for i in SchemaService().validate_report(ds, schema).issues
        if i.rule_id == "validity.range_min_max"
    ]
    assert len(issues) == 1
    assert issues[0].location.row == 0


def test_type_mismatch() -> None:
    schema = _schema(ColumnSchema(name="age", type=ColumnType.INTEGER))
    ds = FakeDataset(["age"], [["not-a-number"]])
    assert any(
        i.rule_id == "validity.type_mismatch"
        for i in SchemaService().validate_report(ds, schema).issues
    )


def test_uniqueness_primary_key() -> None:
    schema = _schema(ColumnSchema(name="id"), primary_key=("id",))
    ds = FakeDataset(["id"], [["1"], ["2"], ["1"]])
    report = SchemaService().validate_report(ds, schema)
    dupes = [i for i in report.issues if i.rule_id == "uniqueness.column_unique"]
    assert len(dupes) == 1
    assert dupes[0].location.row == 2


def test_clean_data_passes() -> None:
    schema = _schema(
        ColumnSchema(name="email", required=True, constraints=Constraints(regex=r".+@.+"))
    )
    ds = FakeDataset(["email"], [["a@x.com"], ["b@y.com"]])
    assert SchemaService().validate_report(ds, schema).issues == ()


def test_validate_yields_issues_port_method() -> None:
    schema = _schema(ColumnSchema(name="email", required=True))
    ds = FakeDataset(["email"], [[""]])
    issues = list(SchemaService().validate(ds, schema))
    assert any(i.rule_id == "completeness.required_missing" for i in issues)


def test_uniqueness_skips_unmapped_and_empty() -> None:
    # 'id' is unique but absent from the data (unmapped) -> skipped, no crash.
    schema = _schema(ColumnSchema(name="id", constraints=Constraints(unique=True)))
    ds = FakeDataset(["name"], [["alice"]])
    report = SchemaService().validate_report(ds, schema)
    assert not [i for i in report.issues if i.rule_id == "uniqueness.column_unique"]


def test_uniqueness_ignores_empty_values() -> None:
    schema = _schema(ColumnSchema(name="id", constraints=Constraints(unique=True)))
    ds = FakeDataset(["id"], [[""], [""], ["x"]])
    report = SchemaService().validate_report(ds, schema)
    assert not [i for i in report.issues if i.rule_id == "uniqueness.column_unique"]


def test_length_constraint_via_service() -> None:
    schema = _schema(ColumnSchema(name="code", constraints=Constraints(max_len=2)))
    ds = FakeDataset(["code"], [["abc"]])
    assert any(
        i.rule_id == "validity.length_constraint"
        for i in SchemaService().validate_report(ds, schema).issues
    )


def test_infer_high_cardinality_and_empty_columns() -> None:
    ds = FakeDataset(
        ["many", "blank"],
        [[f"v{i}", ""] for i in range(30)],
    )
    schema = SchemaService().infer(ds)
    by_name = {c.name: c for c in schema.columns}
    assert by_name["many"].type is ColumnType.STRING  # too many distinct -> not enum
    assert by_name["blank"].type is ColumnType.STRING  # all empty -> string
    assert by_name["blank"].required is False


def test_infer_draft_schema() -> None:
    ds = FakeDataset(
        ["id", "active", "dept"],
        [["1", "true", "HR"], ["2", "false", "FIN"], ["3", "true", "HR"]],
    )
    schema = SchemaService().infer(ds)
    by_name = {c.name: c for c in schema.columns}
    assert by_name["id"].type is ColumnType.INTEGER
    assert by_name["active"].type is ColumnType.BOOLEAN
    assert by_name["dept"].type is ColumnType.ENUM
    assert by_name["dept"].constraints.enum == ("FIN", "HR")
    assert by_name["id"].required is True  # all non-empty
