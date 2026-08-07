"""Shared parser infrastructure.

The CSV parser is the reference implementation; every format parser subclasses
:class:`StreamingParser` so they share one lifecycle — sniff → read → chunk → progress →
cancellation → statistics → :class:`ParseResult` — and produce an equivalent ``Dataset`` and
``ParseResult`` regardless of input format. Only the format-specific *reading* differs;
``ImportService`` needs no parser-specific logic.

See ``docs/03-engine/09-parsers.md``.
"""

from __future__ import annotations

import abc
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from importdoctor.domain.errors import OperationCancelled
from importdoctor.domain.models.column import ColumnSpec
from importdoctor.domain.models.dataset import DatasetChunk
from importdoctor.domain.models.issue import Issue, Location, LocationScope, Severity
from importdoctor.domain.models.parsing import ParseResult, ParseStats, SniffResult
from importdoctor.domain.models.session import ParseOptions
from importdoctor.domain.ports import CancellationToken, DatasetSink, ProgressFn
from importdoctor.domain.types import CellValue

#: One streamed batch: column-name -> values (all columns equal length).
ChunkData = Mapping[str, Sequence[CellValue]]


@dataclass(slots=True)
class ParsePlan:
    """The format-specific result of :meth:`StreamingParser._read`.

    ``batches`` is a (lazy) iterator of column-wise batches that the shared loop streams into
    the sink, checking cancellation and reporting progress between batches.
    """

    columns: list[ColumnSpec]
    batches: Iterator[ChunkData]
    encoding_used: str
    total_rows: int | None = None
    issues: list[Issue] = field(default_factory=list)


def column_specs(names: Sequence[str]) -> list[ColumnSpec]:
    """Build ``ColumnSpec``s from ordered column names."""
    return [ColumnSpec(name=name, index=i) for i, name in enumerate(names)]


def dedupe_names(names: Sequence[str]) -> list[str]:
    """De-duplicate header names deterministically (spec §5.4).

    Empty names become ``column_<n>``; repeats gain a ``_2``, ``_3`` suffix.
    """
    out: list[str] = []
    counts: dict[str, int] = {}
    for i, raw in enumerate(names):
        name = raw or f"column_{i + 1}"
        if name in counts:
            counts[name] += 1
            name = f"{name}_{counts[name]}"
        else:
            counts[name] = 1
        out.append(name)
    return out


def looks_like_header(rows: Sequence[Sequence[str]]) -> bool:
    """Heuristic: a first row with no numeric-looking cells is likely a header."""
    if not rows:
        return True
    return not any(_numeric(cell) for cell in rows[0])


def _numeric(value: str) -> bool:
    candidate = value.strip().replace(",", "")
    if not candidate:
        return False
    try:
        float(candidate)
    except ValueError:
        return False
    return True


def empty_input_issue(format_id: str) -> Issue:
    """A standard INFO issue for an empty/record-less source."""
    return Issue(
        rule_id=f"parser.{format_id}.empty-input",
        severity=Severity.INFO,
        message="There is no data to import.",
        location=Location(LocationScope.DATASET),
    )


class StreamingParser(abc.ABC):
    """Base class implementing the shared parser lifecycle (the ``Parser`` port)."""

    #: Canonical format id, e.g. ``"csv"``.
    format_id: str
    #: File extensions (without dot) this parser handles.
    extensions: frozenset[str]

    def can_parse(self, path: str) -> bool:
        return Path(path).suffix.lower().lstrip(".") in self.extensions

    @abc.abstractmethod
    def sniff(self, path: str) -> SniffResult: ...

    def _resolve(self, path: str, options: ParseOptions) -> ParseOptions:
        """Fill any unset, detection-driven options. Default: use options as-is."""
        return options

    @abc.abstractmethod
    def _read(self, path: str, options: ParseOptions, token: CancellationToken) -> ParsePlan:
        """Open the source and return a :class:`ParsePlan` (columns + lazy batches)."""

    def _verify(
        self, path: str, options: ParseOptions, rows_emitted: int
    ) -> tuple[list[Issue], int]:
        """Check the rows handed back against the source. Returns ``(issues, rows_skipped)``.

        Runs after streaming, because the emitted count is only known then. The default answers
        "nothing to add, nothing skipped"; formats that can reconcile their own row counts
        override it. See :mod:`importdoctor.infrastructure.parsers.integrity`.
        """
        return [], 0

    def parse(
        self,
        path: str,
        options: ParseOptions,
        sink: DatasetSink,
        token: CancellationToken,
        on_progress: ProgressFn | None = None,
    ) -> ParseResult:
        effective = self._resolve(path, options)
        plan = self._read(path, effective, token)
        sink.begin(plan.columns)
        rows_emitted = self._stream(plan, sink, token, on_progress)
        # rows_skipped used to be hard-coded to 0: a field the report printed as fact and the
        # parser never measured. It is now whatever the format can actually establish.
        verified, rows_skipped = self._verify(path, effective, rows_emitted)
        if on_progress is not None:
            on_progress(100)
        return ParseResult(
            dataset=sink.finish(),
            effective_options=effective,
            stats=ParseStats(
                rows_emitted=rows_emitted,
                rows_skipped=rows_skipped,
                columns=len(plan.columns),
                bytes_read=_file_size(path),
                encoding_used=plan.encoding_used,
                truncated=False,
            ),
            issues=[*plan.issues, *verified],
        )

    def _stream(
        self,
        plan: ParsePlan,
        sink: DatasetSink,
        token: CancellationToken,
        on_progress: ProgressFn | None,
    ) -> int:
        rows_emitted = 0
        names = [spec.name for spec in plan.columns]
        for batch in plan.batches:
            if token.is_cancelled():
                raise OperationCancelled("Parsing was cancelled.")
            n_rows = len(batch[names[0]]) if names else 0
            if n_rows == 0:
                continue
            sink.append_chunk(DatasetChunk(start_row=rows_emitted, n_rows=n_rows, data=batch))
            rows_emitted += n_rows
            if on_progress is not None:
                if plan.total_rows:
                    on_progress(min(100, rows_emitted * 100 // plan.total_rows))
                else:
                    on_progress(-1)
        return rows_emitted


def _file_size(path: str) -> int:
    try:
        return Path(path).stat().st_size
    except OSError:
        return 0
