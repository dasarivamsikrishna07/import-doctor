"""Tests for the XML parser (including XXE hardening)."""

from __future__ import annotations

from pathlib import Path

import pytest

from importdoctor.domain.errors import OperationCancelled, ParseError
from importdoctor.domain.models.parsing import ParseResult
from importdoctor.domain.models.session import ParseOptions
from importdoctor.domain.ports import Parser
from importdoctor.infrastructure.dataset.arrow_dataset import ArrowDatasetFactory
from importdoctor.infrastructure.parsers.xml_parser import XmlParser
from tests.fakes.fake_ports import AlwaysCancel, NeverCancel


def _parse(path: Path, options: ParseOptions | None = None) -> ParseResult:
    sink = ArrowDatasetFactory().new_sink()
    return XmlParser().parse(
        str(path), options or ParseOptions(format_id="xml"), sink, NeverCancel()
    )


def test_is_parser() -> None:
    parser = XmlParser()
    assert isinstance(parser, Parser)
    assert parser.format_id == "xml"
    assert parser.can_parse("a.xml")


def test_child_elements_become_columns(tmp_path: Path) -> None:
    f = tmp_path / "d.xml"
    f.write_text(
        "<rows><row><name>alice</name><age>30</age></row>"
        "<row><name>bob</name><age>25</age></row></rows>",
        encoding="utf-8",
    )
    ds = _parse(f).dataset
    assert [c.name for c in ds.columns] == ["name", "age"]
    assert ds.get(0, "name") == "alice"
    assert ds.get(1, "age") == "25"


def test_attributes_become_columns(tmp_path: Path) -> None:
    f = tmp_path / "d.xml"
    f.write_text('<rows><row id="7"><name>alice</name></row></rows>', encoding="utf-8")
    ds = _parse(f).dataset
    assert "@id" in [c.name for c in ds.columns]
    assert ds.get(0, "@id") == "7"


def test_text_only_record(tmp_path: Path) -> None:
    f = tmp_path / "d.xml"
    f.write_text("<rows><row>hello</row><row>world</row></rows>", encoding="utf-8")
    ds = _parse(f).dataset
    assert ds.get(0, "#text") == "hello"


def test_namespaces_stripped(tmp_path: Path) -> None:
    f = tmp_path / "d.xml"
    f.write_text(
        '<ns:rows xmlns:ns="urn:x"><ns:row><ns:name>alice</ns:name></ns:row></ns:rows>',
        encoding="utf-8",
    )
    ds = _parse(f).dataset
    assert [c.name for c in ds.columns] == ["name"]
    assert ds.get(0, "name") == "alice"


def test_record_element_detected(tmp_path: Path) -> None:
    f = tmp_path / "d.xml"
    f.write_text("<data><item><x>1</x></item><item><x>2</x></item></data>", encoding="utf-8")
    sniff = XmlParser().sniff(str(f))
    assert sniff.options.record_path == "item"
    assert _parse(f).dataset.n_rows() == 2


def test_empty_document(tmp_path: Path) -> None:
    f = tmp_path / "d.xml"
    f.write_text("<rows></rows>", encoding="utf-8")
    result = _parse(f)
    assert result.dataset.n_rows() == 0
    assert any(i.rule_id == "parser.xml.empty-input" for i in result.issues)


def test_malformed_raises(tmp_path: Path) -> None:
    f = tmp_path / "d.xml"
    f.write_text("<rows><row></rows>", encoding="utf-8")
    with pytest.raises(ParseError):
        _parse(f)


def test_malformed_raises_with_explicit_record_path(tmp_path: Path) -> None:
    # record_path set -> detection skipped; the error surfaces during record streaming.
    f = tmp_path / "d.xml"
    f.write_text("<rows><row><x>1</x></row><row></rows>", encoding="utf-8")
    with pytest.raises(ParseError):
        _parse(f, ParseOptions(format_id="xml", record_path="row"))


def test_xxe_external_entity_is_blocked(tmp_path: Path) -> None:
    secret = tmp_path / "secret.txt"
    secret.write_text("TOPSECRET", encoding="utf-8")
    f = tmp_path / "d.xml"
    f.write_text(
        f'<?xml version="1.0"?>'
        f'<!DOCTYPE rows [<!ENTITY xxe SYSTEM "file://{secret}">]>'
        f"<rows><row><v>&xxe;</v></row></rows>",
        encoding="utf-8",
    )
    # With DTD/entity resolution disabled, the external entity is never resolved, so the
    # secret is never read — whether lxml rejects the doc or leaves the entity unexpanded.
    try:
        result = _parse(f, ParseOptions(format_id="xml", record_path="row"))
    except ParseError:
        return  # entity/DTD rejected outright — safe
    ds = result.dataset
    leaked = [str(ds.get(row, col.name)) for row in range(ds.n_rows()) for col in ds.columns]
    assert all("TOPSECRET" not in value for value in leaked)


def test_cancellation(tmp_path: Path) -> None:
    f = tmp_path / "d.xml"
    f.write_text("<rows><row><x>1</x></row><row><x>2</x></row></rows>", encoding="utf-8")
    sink = ArrowDatasetFactory().new_sink()
    with pytest.raises(OperationCancelled):
        XmlParser().parse(
            str(f), ParseOptions(format_id="xml", record_path="row"), sink, AlwaysCancel()
        )
