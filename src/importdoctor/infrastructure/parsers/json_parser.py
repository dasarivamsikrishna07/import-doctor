"""JSON / JSON Lines parser adapter (ijson streaming).

Subclasses :class:`StreamingParser`. Supports a root array of objects, JSON Lines
(``.jsonl``/``.ndjson``), and a nested record array via ``record_path``. Nested objects are
flattened to dotted columns; arrays are serialized to JSON strings. Column order is the union
of keys (discovered in a first streaming pass; values stream in a second pass, bounded memory).
See ``docs/03-engine/09-parsers.md`` §7.5.

NOTE (deferred): object-map shape and per-array "explode" handling are documented future
enhancements; today arrays render as JSON strings.
"""

from __future__ import annotations

import json
from collections.abc import Iterator, Mapping
from decimal import Decimal
from pathlib import Path
from typing import BinaryIO

import ijson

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

_LINE_EXTENSIONS = frozenset({"jsonl", "ndjson"})


class JsonParser(StreamingParser):
    """Parser for JSON arrays, JSON Lines, and nested record arrays."""

    format_id = "json"
    extensions = frozenset({"json", "jsonl", "ndjson"})

    def sniff(self, path: str) -> SniffResult:
        sample = Path(path).read_bytes()[:SNIFF_BUDGET_BYTES]
        encoding, encoding_confidence = detection.detect_encoding(sample)
        lines = self._is_lines(path)
        options = ParseOptions(format_id="json", encoding=encoding)
        notes = ("shape: lines" if lines else "shape: array",)
        return SniffResult(
            format_id="json",
            confidence=0.9,
            options=options,
            detected_encoding=encoding,
            encoding_confidence=encoding_confidence,
            sample_preview=(),
            notes=notes,
        )

    def _read(self, path: str, options: ParseOptions, token: CancellationToken) -> ParsePlan:
        encoding = options.encoding or "utf-8"
        lines = self._is_lines(path)
        names = self._collect_columns(path, options, encoding, lines)
        if not names:
            return ParsePlan(
                columns=[],
                batches=iter(()),
                encoding_used=encoding,
                total_rows=0,
                issues=[empty_input_issue(self.format_id)],
            )
        batches = self._batches(path, options, encoding, lines, names)
        return ParsePlan(columns=column_specs(names), batches=batches, encoding_used=encoding)

    def _is_lines(self, path: str) -> bool:
        # JSON Lines is signalled by the .jsonl/.ndjson extension; a ``.json`` file is treated
        # as a JSON value (array, or a nested array addressed via ``record_path``).
        return Path(path).suffix.lower().lstrip(".") in _LINE_EXTENSIONS

    def _collect_columns(
        self, path: str, options: ParseOptions, encoding: str, lines: bool
    ) -> list[str]:
        names: list[str] = []
        seen: set[str] = set()
        for record in self._records(path, options, encoding, lines):
            for key in _flatten(record):
                if key not in seen:
                    seen.add(key)
                    names.append(key)
        return names

    def _batches(
        self, path: str, options: ParseOptions, encoding: str, lines: bool, names: list[str]
    ) -> Iterator[ChunkData]:
        buffer: list[dict[str, CellValue]] = []
        for record in self._records(path, options, encoding, lines):
            buffer.append(_flatten(record))
            if len(buffer) >= options.chunk_rows:
                yield _to_chunk(buffer, names)
                buffer = []
        if buffer:
            yield _to_chunk(buffer, names)

    def _records(
        self, path: str, options: ParseOptions, encoding: str, lines: bool
    ) -> Iterator[Mapping[str, object]]:
        if lines:
            yield from self._line_records(path, encoding)
        else:
            yield from self._array_records(path, options)

    def _line_records(self, path: str, encoding: str) -> Iterator[Mapping[str, object]]:
        with open(path, encoding=encoding) as handle:
            for number, raw in enumerate(handle, start=1):
                text = raw.strip()
                if not text:
                    continue
                try:
                    record = json.loads(text)
                except json.JSONDecodeError as exc:
                    raise ParseError(f"Line {number} is not valid JSON.", detail=str(exc)) from exc
                if isinstance(record, dict):
                    yield record

    def _array_records(self, path: str, options: ParseOptions) -> Iterator[Mapping[str, object]]:
        prefix = f"{options.record_path}.item" if options.record_path else "item"
        handle: BinaryIO = Path(path).open("rb")
        try:
            for record in ijson.items(handle, prefix):
                if isinstance(record, dict):
                    yield record
        except ijson.JSONError as exc:
            raise ParseError("The file is not valid JSON.", detail=str(exc)) from exc
        finally:
            handle.close()


def _flatten(
    obj: Mapping[str, object], prefix: str = "", separator: str = "."
) -> dict[str, CellValue]:
    flat: dict[str, CellValue] = {}
    for key, value in obj.items():
        full = f"{prefix}{separator}{key}" if prefix else str(key)
        if isinstance(value, Mapping):
            flat.update(_flatten(value, full, separator))
        elif isinstance(value, list):
            flat[full] = json.dumps(value, ensure_ascii=False, default=_json_default)
        else:
            flat[full] = _scalar(value)
    return flat


def _scalar(value: object) -> CellValue:
    if isinstance(value, Decimal):
        return float(value)
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)  # pragma: no cover - JSON yields only the types handled above


def _json_default(value: object) -> str:
    return str(value)  # pragma: no cover - guard for non-JSON-native values in arrays


def _to_chunk(rows: list[dict[str, CellValue]], names: list[str]) -> ChunkData:
    data: dict[str, list[CellValue]] = {name: [] for name in names}
    for row in rows:
        for name in names:
            data[name].append(row.get(name))
    return data
