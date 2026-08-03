"""Tests for the SDK façade, param helper, base classes, and test kit."""

from __future__ import annotations

import pytest

import importdoctor.sdk as sdk
from importdoctor.sdk import BaseExporter, BaseParser, BaseRule, param
from importdoctor.sdk.testing import FakeDataset, FakeRuleContext


def test_all_symbols_are_importable() -> None:
    # Every name in __all__ must be a real attribute of the façade.
    for name in sdk.__all__:
        assert hasattr(sdk, name), name


def test_facade_reexports_domain_base_rule() -> None:
    from importdoctor.domain.rules.base import BaseRule as DomainBaseRule

    assert BaseRule is DomainBaseRule


def test_param_reads_and_defaults() -> None:
    p = param("column", str, default="iban")
    ctx = FakeRuleContext(FakeDataset(["iban"], []), params={"column": "acct"})
    assert p.get(ctx) == "acct"
    assert p.get(FakeRuleContext(FakeDataset(["iban"], []))) == "iban"


def test_param_type_check() -> None:
    p = param("strict", bool, default=True)
    ctx = FakeRuleContext(FakeDataset(["x"], []), params={"strict": "nope"})
    with pytest.raises(ValueError, match="must be bool"):
        p.get(ctx)


def test_param_choices_and_validator() -> None:
    choice = param("mode", str, default="a", choices=("a", "b"))
    with pytest.raises(ValueError, match="must be one of"):
        choice.get(FakeRuleContext(FakeDataset(["x"], []), params={"mode": "z"}))

    positive = param("n", int, default=1, validator=lambda v: isinstance(v, int) and v > 0)
    with pytest.raises(ValueError, match="failed validation"):
        positive.get(FakeRuleContext(FakeDataset(["x"], []), params={"n": -3}))


def test_fake_dataset_roundtrip_and_chunks() -> None:
    ds = FakeDataset(["name", "age"], [["alice", "30"], ["bob", "25"], ["carol", "40"]])
    assert ds.n_rows() == 3
    assert [c.name for c in ds.columns] == ["name", "age"]
    assert ds.get(0, "name") == "alice"
    ds.set(0, "name", "ALICE")
    assert ds.get(0, "name") == "ALICE"
    assert list(ds.iter_column("age")) == ["30", "25", "40"]
    chunks = list(ds.chunks(2))
    assert [c.start_row for c in chunks] == [0, 2]
    assert chunks[0].n_rows == 2
    assert chunks[0].data["name"] == ["ALICE", "bob"]


def test_fake_dataset_rejects_bad_chunk_size() -> None:
    with pytest.raises(ValueError, match="chunk size must be positive"):
        list(FakeDataset(["a"], [["1"]]).chunks(0))


def test_base_parser_is_abstract() -> None:
    with pytest.raises(TypeError):
        BaseParser()  # type: ignore[abstract]

    class MyParser(BaseParser):
        parser_id = "acme.parquet"
        formats = ("parquet",)

        def can_parse(self, path: str) -> bool:
            return path.endswith(".parquet")

    parser = MyParser()
    assert parser.api_version == sdk.API_VERSION
    assert parser.can_parse("data.parquet") is True


def test_base_exporter_is_abstract() -> None:
    with pytest.raises(TypeError):
        BaseExporter()  # type: ignore[abstract]

    class MyExporter(BaseExporter):
        exporter_id = "acme.sql"
        fmt = "sql"

        def supports(self, options: object) -> bool:
            return True

    assert MyExporter().supports(object()) is True
