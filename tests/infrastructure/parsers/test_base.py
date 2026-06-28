"""Tests for the shared StreamingParser base (edge branches)."""

from __future__ import annotations

from collections.abc import Iterator

from importdoctor.domain.models.parsing import ParseResult, SniffResult
from importdoctor.domain.models.session import ParseOptions
from importdoctor.domain.ports import CancellationToken
from importdoctor.infrastructure.dataset.arrow_dataset import ArrowDatasetFactory
from importdoctor.infrastructure.parsers.base import (
    ChunkData,
    ParsePlan,
    StreamingParser,
    column_specs,
)
from tests.fakes.fake_ports import NeverCancel


class _FakeParser(StreamingParser):
    format_id = "fake"
    extensions = frozenset({"fake"})

    def __init__(self, batches: list[ChunkData], total: int | None) -> None:
        self._batches = batches
        self._total = total

    def sniff(self, path: str) -> SniffResult:  # pragma: no cover - not exercised here
        return SniffResult(format_id="fake", confidence=1.0, options=ParseOptions(format_id="fake"))

    def _read(self, path: str, options: ParseOptions, token: CancellationToken) -> ParsePlan:
        return ParsePlan(
            columns=column_specs(["a"]),
            batches=iter(self._batches),
            encoding_used="utf-8",
            total_rows=self._total,
        )


def _run(batches: list[ChunkData], total: int | None) -> ParseResult:
    parser = _FakeParser(batches, total)
    sink = ArrowDatasetFactory().new_sink()
    # A non-existent path exercises the _file_size OSError guard (size -> 0).
    return parser.parse("does-not-exist.fake", ParseOptions(format_id="fake"), sink, NeverCancel())


def test_empty_batch_is_skipped_and_missing_file_size_is_zero() -> None:
    result = _run([{"a": []}, {"a": [1, 2]}], total=2)
    assert result.dataset.n_rows() == 2
    assert result.stats.bytes_read == 0  # path does not exist -> guarded to 0


def test_progress_percent_with_known_total() -> None:
    seen: list[int] = []
    parser = _FakeParser([{"a": [1]}, {"a": [2]}], total=2)
    sink = ArrowDatasetFactory().new_sink()
    parser.parse(
        "x.fake", ParseOptions(format_id="fake"), sink, NeverCancel(), on_progress=seen.append
    )
    assert seen[-1] == 100
    assert 50 in seen  # 1/2 rows -> 50%


def _empty() -> Iterator[ChunkData]:
    return iter(())


def test_can_parse_uses_extensions() -> None:
    assert _FakeParser([], 0).can_parse("file.fake")
    assert not _FakeParser([], 0).can_parse("file.csv")
