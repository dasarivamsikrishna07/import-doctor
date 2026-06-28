"""XML parser adapter (lxml ``iterparse``, XXE-hardened, streaming).

Subclasses :class:`StreamingParser`. One repeating record element becomes one row; child
elements and (optionally) attributes become columns; namespaces are stripped to local names.
Column order is the union of keys across records (two-pass, bounded memory). The parser is
hardened against XXE / entity-expansion attacks. See ``docs/03-engine/09-parsers.md`` §7.6, §11.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

from lxml import etree

from importdoctor.constants import SNIFF_BUDGET_BYTES
from importdoctor.domain.errors import ParseError
from importdoctor.domain.models.parsing import SniffResult
from importdoctor.domain.models.session import ParseOptions
from importdoctor.domain.ports import CancellationToken
from importdoctor.domain.types import CellValue
from importdoctor.infrastructure.parsers import detection
from importdoctor.infrastructure.parsers.base import (
    ChunkData,
    ParsePlan,
    StreamingParser,
    column_specs,
    empty_input_issue,
)

# Hardened iterparse options: no external entities, DTDs, or network access.
_HARDENING: dict[str, Any] = {
    "resolve_entities": False,
    "no_network": True,
    "load_dtd": False,
    "dtd_validation": False,
    "huge_tree": False,
}
_ATTRIBUTE_PREFIX = "@"


class XmlParser(StreamingParser):
    """Parser for XML documents with a repeating record element."""

    format_id = "xml"
    extensions = frozenset({"xml"})

    def sniff(self, path: str) -> SniffResult:
        sample = Path(path).read_bytes()[:SNIFF_BUDGET_BYTES]
        encoding, encoding_confidence = detection.detect_encoding(sample)
        record_tag = self._detect_record_tag(path)
        options = ParseOptions(format_id="xml", encoding=encoding, record_path=record_tag)
        return SniffResult(
            format_id="xml",
            confidence=0.9 if record_tag else 0.4,
            options=options,
            detected_encoding=encoding,
            encoding_confidence=encoding_confidence,
            sample_preview=(),
            notes=(f"record element: {record_tag or 'unknown'}",),
        )

    def _resolve(self, path: str, options: ParseOptions) -> ParseOptions:
        if options.record_path is not None:
            return options
        return dataclasses.replace(options, record_path=self._detect_record_tag(path))

    def _read(self, path: str, options: ParseOptions, token: CancellationToken) -> ParsePlan:
        encoding = options.encoding or "utf-8"
        record_tag = options.record_path
        if not record_tag:
            return ParsePlan(
                columns=[],
                batches=iter(()),
                encoding_used=encoding,
                total_rows=0,
                issues=[empty_input_issue(self.format_id)],
            )
        names = self._collect_columns(path, record_tag)
        if not names:
            return ParsePlan(
                columns=[],
                batches=iter(()),
                encoding_used=encoding,
                total_rows=0,
                issues=[empty_input_issue(self.format_id)],
            )
        batches = self._batches(path, record_tag, names, options.chunk_rows)
        return ParsePlan(columns=column_specs(names), batches=batches, encoding_used=encoding)

    def _collect_columns(self, path: str, record_tag: str) -> list[str]:
        names: list[str] = []
        seen: set[str] = set()
        for record in self._records(path, record_tag):
            for key in record:
                if key not in seen:
                    seen.add(key)
                    names.append(key)
        return names

    def _batches(
        self, path: str, record_tag: str, names: list[str], chunk_rows: int
    ) -> Iterator[ChunkData]:
        buffer: list[Mapping[str, CellValue]] = []
        for record in self._records(path, record_tag):
            buffer.append(record)
            if len(buffer) >= chunk_rows:
                yield _to_chunk(buffer, names)
                buffer = []
        if buffer:
            yield _to_chunk(buffer, names)

    def _records(self, path: str, record_tag: str) -> Iterator[Mapping[str, CellValue]]:
        try:
            context = etree.iterparse(path, events=("end",), **_HARDENING)
            for _event, element in context:
                if _localname(element.tag) != record_tag:
                    continue
                yield _record_dict(element)
                element.clear()
                while element.getprevious() is not None:
                    del element.getparent()[0]
        except etree.XMLSyntaxError as exc:
            raise ParseError("The file is not well-formed XML.", detail=str(exc)) from exc

    def _detect_record_tag(self, path: str) -> str | None:
        counts: dict[str, int] = {}
        depth = 0
        try:
            for event, element in etree.iterparse(path, events=("start", "end"), **_HARDENING):
                if event == "start":
                    depth += 1
                else:
                    if depth == 2:
                        local = _localname(element.tag)
                        counts[local] = counts.get(local, 0) + 1
                    depth -= 1
                    element.clear()
        except etree.XMLSyntaxError as exc:
            raise ParseError("The file is not well-formed XML.", detail=str(exc)) from exc
        if not counts:
            return None
        return max(counts, key=lambda k: counts[k])


def _record_dict(element: Any) -> dict[str, CellValue]:
    record: dict[str, CellValue] = {}
    for key, value in element.attrib.items():
        record[f"{_ATTRIBUTE_PREFIX}{_localname(key)}"] = value
    children = list(element)
    if not children and element.text and element.text.strip():
        record["#text"] = element.text.strip()
    for child in children:
        record[_localname(child.tag)] = (child.text or "").strip()
    return record


def _to_chunk(rows: list[Mapping[str, CellValue]], names: list[str]) -> ChunkData:
    data: dict[str, list[CellValue]] = {name: [] for name in names}
    for row in rows:
        for name in names:
            data[name].append(row.get(name))
    return data


def _localname(tag: object) -> str:
    text = str(tag)
    return text.rsplit("}", 1)[-1] if "}" in text else text
