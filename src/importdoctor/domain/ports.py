"""All domain ports (interfaces) and their supporting contracts.

Ports are ``typing.Protocol`` structural interfaces; concrete adapters live in
``infrastructure/`` and are bound in the composition root. Several are
``@runtime_checkable`` to support registry/plugin validation (presence checks only —
static typing remains the real contract). This module is pure (stdlib + ``typing``).

Canonical reference: ``docs/06-development/03-data-models-and-interfaces.md``.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from importdoctor.domain.models.column import ColumnSpec
from importdoctor.domain.models.dataset import Dataset, DatasetChunk
from importdoctor.domain.models.duplicates import (
    DuplicateGroup,
    NormalizationOptions,
    RepresentativeStrategy,
)
from importdoctor.domain.models.export import ExportOptions, ExportResult
from importdoctor.domain.models.fix import Changeset
from importdoctor.domain.models.health import Dimension
from importdoctor.domain.models.issue import Issue
from importdoctor.domain.models.parsing import ParseResult, SniffResult
from importdoctor.domain.models.recovery import JournalReadResult, JournalRecord
from importdoctor.domain.models.report import Report
from importdoctor.domain.models.schema import HeaderMapping, InferenceOptions, Schema
from importdoctor.domain.models.session import ParseOptions, Session, SourceRef
from importdoctor.domain.models.template import Template

# The richer Rule/Fixer contracts and the rule category enum live in domain/rules/base.py
# (adopted 2026-06-28). Re-exported here (via __all__) so callers can keep importing them
# from ports.
from importdoctor.domain.rules.base import AnyRule, Fixer, Rule, RuleMetadata, RuleScope

__all__ = [
    "CancellationToken",
    "ChangeLogWriter",
    "ConfigStore",
    "DatasetFactory",
    "DatasetSink",
    "DuplicateDetector",
    "ExportOptions",
    "ExportResult",
    "Exporter",
    "Fixer",
    "LockAcquisition",
    "Logger",
    "Parser",
    "PluginInfo",
    "ProcessLock",
    "ProgressFn",
    "RecoveryJournal",
    "ReportRenderer",
    "ReportWriter",
    "Rule",
    "RuleMetadata",
    "RuleRegistry",
    "RuleScope",
    "SchemaValidator",
    "SessionStore",
    "TemplateProvider",
]

# --------------------------------------------------------------------------------------
# Supporting contracts (referenced by ports/services; not full domain entities).
# --------------------------------------------------------------------------------------

ProgressFn = Callable[[int], None]
"""Progress callback receiving 0..100 (or rows processed)."""


@runtime_checkable
class CancellationToken(Protocol):
    """Cooperative cancellation; checked between chunks by long-running operations."""

    def is_cancelled(self) -> bool: ...

    def cancel(self) -> None: ...


@runtime_checkable
class DatasetSink(Protocol):
    """Receives streamed chunks during parsing; backed by the Arrow dataset store."""

    def begin(self, columns: Sequence[ColumnSpec]) -> None: ...

    def append_chunk(self, chunk: DatasetChunk) -> None: ...

    def finish(self) -> Dataset: ...


@runtime_checkable
class DatasetFactory(Protocol):
    """Creates dataset sinks/instances (Arrow-backed, with spill/mmap)."""

    def new_sink(self) -> DatasetSink: ...


@dataclass(frozen=True, slots=True)
class PluginInfo:
    """Result of plugin discovery (from ``plugin.toml``). See ``docs/04-plugins/``."""

    plugin_id: str
    name: str
    version: str
    api_version: str
    entry_points: tuple[str, ...]
    permissions: tuple[str, ...]
    enabled: bool = True
    error: str | None = None


# --------------------------------------------------------------------------------------
# Capability ports.
# --------------------------------------------------------------------------------------


@runtime_checkable
class Parser(Protocol):
    """Streams a source file into a :class:`Dataset`. One adapter per format.

    Implementations must stream (never load a whole large file into memory) and must be
    cancellable by checking the token between chunks.
    """

    @property
    def format_id(self) -> str:
        """Canonical format handled: ``csv|tsv|xlsx|xls|json|xml``."""
        ...

    def can_parse(self, path: str) -> bool:
        """Cheap check (extension + light content sniff) whether this parser fits ``path``."""
        ...

    def sniff(self, path: str) -> SniffResult:
        """Bounded probe: detect dialect/charset/header and return a ``SniffResult``.

        Must not raise on malformed content — encode uncertainty in ``confidence``.
        """
        ...

    def parse(
        self,
        path: str,
        options: ParseOptions,
        sink: DatasetSink,
        token: CancellationToken,
        on_progress: ProgressFn | None = None,
    ) -> ParseResult:
        """Stream the file in chunks into ``sink``, honoring progress and cancellation.

        Returns a ``ParseResult`` (dataset + non-fatal issues + effective options + stats).

        Raises:
            UnsupportedFormatError: If the file is not of this parser's format.
            ParseError: On fatal, unrecoverable conditions.
        """
        ...


@runtime_checkable
class Exporter(Protocol):
    """Streams a :class:`Dataset` to an output file in one format (atomic write)."""

    @property
    def format_id(self) -> str:
        """Canonical format produced: ``csv|tsv|xlsx|json|xml``."""
        ...

    @property
    def extensions(self) -> frozenset[str]:
        """File extensions (without dot) this exporter produces."""
        ...

    @property
    def default_extension(self) -> str:
        """The default file extension (without dot)."""
        ...

    def supports(self, options: ExportOptions) -> bool:
        """Whether this exporter can honor ``options`` (cheap, no I/O)."""
        ...

    def export(
        self,
        dataset: Dataset,
        path: str,
        options: ExportOptions,
        token: CancellationToken,
        on_progress: ProgressFn | None = None,
    ) -> ExportResult:
        """Stream ``dataset`` to ``path`` atomically, honoring progress and cancellation.

        Returns an ``ExportResult`` (path + stats + optional change-log path).

        Raises:
            ExportError: On write failure.
            OperationCancelled: If cancelled mid-write (target left untouched).
        """
        ...


@runtime_checkable
class ChangeLogWriter(Protocol):
    """Writes a change-log sidecar for an export. Concrete: ChangeLogExporter."""

    def write(self, changeset: Changeset, export_path: str, options: ExportOptions) -> str:
        """Write the change-log next to ``export_path`` and return its path."""
        ...


@runtime_checkable
class ReportRenderer(Protocol):
    """Renders a :class:`Report` to a concrete document format (text).

    New output formats (PDF/HTML) implement this port against the same ``Report`` model, so the
    report-building business logic never changes. Concrete: MarkdownReportRenderer.
    """

    @property
    def format_id(self) -> str:
        """Stable format identifier (e.g. ``"markdown"``)."""
        ...

    @property
    def extension(self) -> str:
        """Suggested file extension including the dot (e.g. ``".md"``)."""
        ...

    def render(self, report: Report) -> str:
        """Render ``report`` deterministically to text (pure; no I/O, no clock)."""
        ...


@runtime_checkable
class ReportWriter(Protocol):
    """Persists rendered report text atomically. Concrete: AtomicReportWriter."""

    def write(self, text: str, path: str, *, overwrite: bool = True) -> None:
        """Write ``text`` to ``path`` atomically (temp + rename); source files untouched."""
        ...


@runtime_checkable
class TemplateProvider(Protocol):
    """Supplies target-system templates. Concrete: BuiltinTemplateCatalog (bundled JSON).

    Implementations return templates deterministically ordered so the picker is stable, and load
    everything they have — the catalog scales to unlimited systems grouped by ``category``.
    """

    def list(self) -> tuple[Template, ...]:
        """All available templates, deterministically ordered (category, then system/object)."""
        ...

    def get(self, template_id: str) -> Template | None:
        """The template for ``template_id``, or ``None`` if unknown."""
        ...


@runtime_checkable
class DuplicateDetector(Protocol):
    """Finds duplicate groups over selected key columns. Concrete: ExactDuplicateDetector."""

    def detect(
        self,
        dataset: Dataset,
        key_columns: Sequence[str],
        cancel: CancellationToken,
        options: NormalizationOptions | None = None,
        representative: RepresentativeStrategy = RepresentativeStrategy.FIRST,
    ) -> list[DuplicateGroup]:
        """Return duplicate groups (each of ≥2 rows), deterministically ordered."""
        ...


@runtime_checkable
class SchemaValidator(Protocol):
    """Validates a :class:`Dataset` against a :class:`Schema`, maps headers, infers schemas.

    Realized by the application ``SchemaService`` (the rule engine it compiles into lives in
    the application layer). See ``docs/03-engine/04-schema-validation.md``.
    """

    def map_headers(self, columns: Sequence[str], schema: Schema) -> HeaderMapping:
        """Bind incoming column names to schema columns (exact → alias → normalized)."""
        ...

    def validate(
        self, dataset: Dataset, schema: Schema, mapping: HeaderMapping | None = None
    ) -> Iterator[Issue]:
        """Stream issues for type mismatches, missing required columns, failed constraints."""
        ...

    def infer(self, sample: Dataset, options: InferenceOptions | None = None) -> Schema:
        """Infer a draft schema (types, required, simple constraints) from a sample."""
        ...


@runtime_checkable
class RuleRegistry(Protocol):
    """Central registry of rules, fixers, parsers, exporters, and schemas.

    Built-ins self-register at import time; plugins register at runtime. Services resolve
    capabilities here uniformly regardless of origin.
    """

    def register_rule(self, rule: AnyRule) -> None:
        """Register a rule. Raises ``PluginError`` on a duplicate ``rule_id``."""
        ...

    def register_fixer(self, fixer: Fixer) -> None:
        """Register a fixer, paired to its rule by ``rule_id``."""
        ...

    def register_parser(self, parser: Parser) -> None: ...

    def register_exporter(self, exporter: Exporter) -> None: ...

    def register_schema(self, schema: Schema) -> None: ...

    def get(self, rule_id: str) -> AnyRule:
        """The rule for ``rule_id``. Raises ``PluginError`` if not registered."""
        ...

    def rule(self, rule_id: str) -> AnyRule | None:
        """The rule for ``rule_id``, or ``None`` if not registered."""
        ...

    def fixer_for(self, rule_id: str) -> Fixer | None:
        """The fixer paired to ``rule_id``, if any."""
        ...

    def metadata(self, rule_id: str) -> RuleMetadata:
        """The metadata for ``rule_id``. Raises ``PluginError`` if not registered."""
        ...

    def all_rules(self) -> Sequence[AnyRule]:
        """All rules, ordered by ``rule_id`` (for deterministic execution)."""
        ...

    def by_category(self, category: RuleScope) -> Sequence[AnyRule]: ...

    def by_dimension(self, dimension: Dimension) -> Sequence[AnyRule]: ...

    def parser_for(self, format_id: str) -> Parser | None: ...

    def exporter_for(self, format_id: str) -> Exporter | None: ...

    def all_parsers(self) -> Mapping[str, Parser]: ...

    def all_exporters(self) -> Mapping[str, Exporter]: ...


@runtime_checkable
class ConfigStore(Protocol):
    """Typed, persistent preferences. Concrete adapter is QSettings-backed."""

    def get_str(self, key: str, default: str = "") -> str: ...

    def get_int(self, key: str, default: int = 0) -> int: ...

    def get_float(self, key: str, default: float = 0.0) -> float: ...

    def get_bool(self, key: str, default: bool = False) -> bool: ...

    def get_json(self, key: str, default: object = None) -> object:
        """Get a JSON-serializable structured value (lists/dicts)."""
        ...

    def set(self, key: str, value: object) -> None: ...

    def remove(self, key: str) -> None: ...

    def contains(self, key: str) -> bool: ...

    def keys(self, prefix: str = "") -> tuple[str, ...]: ...

    def sync(self) -> None:
        """Flush pending writes to the backing store."""
        ...


@runtime_checkable
class SessionStore(Protocol):
    """Persists/restores sessions and maintains the write-ahead autosave journal.

    Writes are atomic (temp + rename). Concrete adapter serializes to JSON.
    """

    def save(self, session: Session, path: str) -> None:
        """Serialize a session to ``path`` atomically."""
        ...

    def load(self, path: str) -> Session:
        """Deserialize a session.

        Raises:
            SessionError: On incompatible or corrupt data.
        """
        ...

    def autosave(self, session: Session) -> None:
        """Flush session + fix journal to the autosave file in the user-data dir (atomic)."""
        ...

    def has_recovery(self) -> bool:
        """True if an autosave from an abnormal exit is present."""
        ...

    def load_recovery(self) -> Session | None:
        """Load the recoverable session, if any, for the restore prompt."""
        ...

    def clear_recovery(self) -> None:
        """Discard the autosave (after clean save/close or declined restore)."""
        ...

    def list_recent(self) -> tuple[SourceRef, ...]: ...


@runtime_checkable
class RecoveryJournal(Protocol):
    """Append-only write-ahead log of committed fix transactions (crash recovery).

    Records are appended with per-line integrity and ``fsync`` (the durability point). On read,
    a torn or corrupt trailing line is dropped and reported via
    :attr:`~importdoctor.domain.models.recovery.JournalReadResult.partial`. See
    ``docs/02-architecture/08-crash-recovery.md`` §4/§6.
    """

    def append(self, record: JournalRecord) -> None:
        """Append one transaction record and flush it durably (append + fsync)."""
        ...

    def read_valid(self) -> JournalReadResult:
        """Read all valid records in ``seq`` order, dropping a torn/corrupt trailing line."""
        ...

    def compact(self, keep_after_seq: int) -> None:
        """Rewrite the log keeping only records with ``seq > keep_after_seq`` (atomic)."""
        ...

    def exists(self) -> bool:
        """True if a journal file is present."""
        ...

    def clear(self) -> None:
        """Remove the journal (after a clean save/close or a completed/declined restore)."""
        ...


@runtime_checkable
class ProcessLock(Protocol):
    """Single-instance lock + abnormal-exit detector (``recovery/app.lock``).

    Records this process's pid and start time under an OS advisory lock. A lock left behind by
    a dead process is *stale* and is reclaimed on acquire — a stale reclaim is the crash signal.
    See ``docs/02-architecture/08-crash-recovery.md`` §7.
    """

    def acquire(self) -> LockAcquisition:
        """Attempt to take the lock, reporting whether a stale (crashed) lock was reclaimed."""
        ...

    def release(self) -> None:
        """Release and remove the lock (clean-exit path); idempotent."""
        ...


@dataclass(frozen=True)
class LockAcquisition:
    """Outcome of :meth:`ProcessLock.acquire`.

    Attributes:
        acquired: True if this process now holds the lock.
        another_instance: True if a *live* process already holds it (single-instance case).
        stale_reclaimed: True if a lock left by a dead process was reclaimed (crash signal).
    """

    acquired: bool
    another_instance: bool
    stale_reclaimed: bool


@runtime_checkable
class Logger(Protocol):
    """Structured, leveled logging. Logs are local-only — no telemetry, no network."""

    def debug(self, event: str, **context: object) -> None: ...

    def info(self, event: str, **context: object) -> None: ...

    def warning(self, event: str, **context: object) -> None: ...

    def error(self, event: str, **context: object) -> None: ...

    def exception(self, event: str, **context: object) -> None:
        """Log at ERROR with the active exception's traceback (to file only)."""
        ...

    def child(self, **context: object) -> Logger:
        """Return a logger that binds additional context to every record."""
        ...

    def close(self) -> None:
        """Flush and close handlers (called at shutdown)."""
        ...
