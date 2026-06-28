"""Tests for the JSON / JSON Lines parser."""

from __future__ import annotations

from pathlib import Path

import pytest

from importdoctor.domain.errors import OperationCancelled, ParseError
from importdoctor.domain.models.parsing import ParseResult
from importdoctor.domain.models.session import ParseOptions
from importdoctor.domain.ports import Parser
from importdoctor.infrastructure.dataset.arrow_dataset import ArrowDatasetFactory
from importdoctor.infrastructure.parsers.json_parser import JsonParser
from tests.fakes.fake_ports import AlwaysCancel, NeverCancel


def _parse(path: Path, options: ParseOptions | None = None) -> ParseResult:
    sink = ArrowDatasetFactory().new_sink()
    return JsonParser().parse(
        str(path), options or ParseOptions(format_id="json"), sink, NeverCancel()
    )


def test_is_parser() -> None:
    parser = JsonParser()
    assert isinstance(parser, Parser)
    assert parser.format_id == "json"
    assert parser.can_parse("a.json") and parser.can_parse("a.jsonl")


def test_array_of_objects(tmp_path: Path) -> None:
    f = tmp_path / "d.json"
    f.write_text('[{"name": "alice", "age": 30}, {"name": "bob", "age": 25}]', encoding="utf-8")
    ds = _parse(f).dataset
    assert [c.name for c in ds.columns] == ["name", "age"]
    assert ds.get(0, "name") == "alice"
    assert ds.get(1, "age") == 25


def test_union_of_keys(tmp_path: Path) -> None:
    f = tmp_path / "d.json"
    f.write_text('[{"a": 1}, {"b": 2}]', encoding="utf-8")
    ds = _parse(f).dataset
    assert [c.name for c in ds.columns] == ["a", "b"]
    assert ds.get(0, "b") is None  # missing key -> null
    assert ds.get(1, "a") is None


def test_nested_flattening(tmp_path: Path) -> None:
    f = tmp_path / "d.json"
    f.write_text('[{"addr": {"city": "NYC", "zip": "10001"}}]', encoding="utf-8")
    ds = _parse(f).dataset
    assert [c.name for c in ds.columns] == ["addr.city", "addr.zip"]
    assert ds.get(0, "addr.city") == "NYC"


def test_array_value_becomes_json_string(tmp_path: Path) -> None:
    f = tmp_path / "d.json"
    f.write_text('[{"tags": [1, 2, 3]}]', encoding="utf-8")
    ds = _parse(f).dataset
    assert ds.get(0, "tags") == "[1, 2, 3]"


def test_numbers_typed(tmp_path: Path) -> None:
    f = tmp_path / "d.json"
    f.write_text('[{"i": 5, "f": 1.5}]', encoding="utf-8")
    ds = _parse(f).dataset
    assert ds.get(0, "i") == 5
    assert ds.get(0, "f") == 1.5


def test_json_lines(tmp_path: Path) -> None:
    f = tmp_path / "d.jsonl"
    f.write_text('{"a": 1}\n{"a": 2}\n', encoding="utf-8")
    ds = _parse(f).dataset
    assert ds.n_rows() == 2
    assert ds.get(1, "a") == 2


def test_record_path(tmp_path: Path) -> None:
    f = tmp_path / "d.json"
    f.write_text('{"data": {"items": [{"x": 1}, {"x": 2}]}}', encoding="utf-8")
    ds = _parse(f, ParseOptions(format_id="json", record_path="data.items")).dataset
    assert ds.n_rows() == 2
    assert ds.get(0, "x") == 1


def test_empty_array(tmp_path: Path) -> None:
    f = tmp_path / "d.json"
    f.write_text("[]", encoding="utf-8")
    result = _parse(f)
    assert result.dataset.n_rows() == 0
    assert any(i.rule_id == "parser.json.empty-input" for i in result.issues)


def test_invalid_json_raises(tmp_path: Path) -> None:
    f = tmp_path / "d.json"
    f.write_text("[{bad}]", encoding="utf-8")
    with pytest.raises(ParseError):
        _parse(f)


def test_invalid_jsonl_line_raises(tmp_path: Path) -> None:
    f = tmp_path / "d.jsonl"
    f.write_text('{"a": 1}\nnot json\n', encoding="utf-8")
    with pytest.raises(ParseError):
        _parse(f)


def test_cancellation(tmp_path: Path) -> None:
    f = tmp_path / "d.json"
    f.write_text('[{"a": 1}, {"a": 2}]', encoding="utf-8")
    sink = ArrowDatasetFactory().new_sink()
    with pytest.raises(OperationCancelled):
        JsonParser().parse(str(f), ParseOptions(format_id="json"), sink, AlwaysCancel())


def test_sniff_array(tmp_path: Path) -> None:
    f = tmp_path / "d.json"
    f.write_text('[{"a": 1}]', encoding="utf-8")
    sniff = JsonParser().sniff(str(f))
    assert sniff.format_id == "json"
    assert sniff.notes == ("shape: array",)


def test_sniff_lines(tmp_path: Path) -> None:
    f = tmp_path / "d.jsonl"
    f.write_text('{"a": 1}\n', encoding="utf-8")
    assert JsonParser().sniff(str(f)).notes == ("shape: lines",)


def test_chunked_streaming(tmp_path: Path) -> None:
    f = tmp_path / "d.json"
    f.write_text('[{"a": 1}, {"a": 2}, {"a": 3}]', encoding="utf-8")
    ds = _parse(f, ParseOptions(format_id="json", chunk_rows=1)).dataset
    assert ds.n_rows() == 3
    assert [ds.get(i, "a") for i in range(3)] == [1, 2, 3]


def test_jsonl_skips_blank_lines(tmp_path: Path) -> None:
    f = tmp_path / "d.jsonl"
    f.write_text('{"a": 1}\n\n{"a": 2}\n', encoding="utf-8")
    assert _parse(f).dataset.n_rows() == 2
