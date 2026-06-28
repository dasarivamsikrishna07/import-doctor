"""Parser result value objects: :class:`SniffResult`, :class:`ParseStats`,
:class:`ParseResult`.

These are the hybrid return types for the ``Parser`` port (see
``docs/03-engine/09-parsers.md`` §4): ``sniff()`` returns a ``SniffResult``; ``parse()``
returns a ``ParseResult`` wrapping the produced :class:`Dataset` plus non-fatal parse
issues, the effective options used, and run statistics.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from importdoctor.domain.models.dataset import Dataset
from importdoctor.domain.models.issue import Issue
from importdoctor.domain.models.session import ParseOptions


@dataclass(frozen=True, slots=True)
class SniffResult:
    """The outcome of a bounded ``sniff()`` probe.

    Attributes:
        format_id: Detected format (``csv``/``xlsx``/...).
        confidence: Detection confidence in ``[0, 1]``.
        options: Best-guess options to seed the import dialog.
        detected_encoding: Detected text encoding, if applicable.
        encoding_confidence: Confidence of the encoding guess in ``[0, 1]``.
        sample_preview: First rows (as strings) for the UI preview grid.
        notes: Human-readable hints, e.g. "delimiter ';' detected".
    """

    format_id: str
    confidence: float
    options: ParseOptions
    detected_encoding: str | None = None
    encoding_confidence: float = 0.0
    sample_preview: tuple[tuple[str, ...], ...] = ()
    notes: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ParseStats:
    """Statistics about one parse run."""

    rows_emitted: int
    rows_skipped: int
    columns: int
    bytes_read: int
    encoding_used: str
    truncated: bool = False


@dataclass(slots=True)
class ParseResult:
    """The product of a successful ``parse()``.

    Mutable only in that ``issues`` is accumulated during the parse. ``dataset`` is usable
    even when ``issues`` is non-empty — the product's job is to show and fix dirty data.
    """

    dataset: Dataset
    effective_options: ParseOptions
    stats: ParseStats
    issues: list[Issue] = field(default_factory=list)
