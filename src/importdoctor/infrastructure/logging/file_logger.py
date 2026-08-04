"""``RotatingFileLogger``: the stdlib-``logging`` adapter for the :class:`Logger` port.

Local only — a rotating file handler in the OS log directory, plain-text records with a sanitized
JSON context tail, and a correlation id bound via :meth:`RotatingFileLogger.child`. **No network
handlers are ever attached** (enforced by a unit test), honoring the no-telemetry guarantee. Paths
in context can be redacted to filenames per the ``privacy/redact_paths`` setting. See
``docs/02-architecture/07-error-handling-and-logging.md`` §6/§8/§9.
"""

from __future__ import annotations

import json
import logging
import ntpath
import os
import posixpath
import tempfile
from collections.abc import Mapping
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Final

_ROOT_LOGGER_NAME: Final = "importdoctor"
_LOG_FILENAME: Final = "import-doctor.log"
_MAX_BYTES: Final = 5 * 1024 * 1024
_BACKUP_COUNT: Final = 5
_QUIET_LIBRARIES: Final = ("openpyxl", "lxml", "urllib3", "charset_normalizer")
_CRASH_RETENTION: Final = 20


def _redact(value: object, *, redact_paths: bool) -> object:
    """Redact an absolute path's directory portion (keep the filename) when enabled.

    Separator-agnostic on purpose: Qt hands back ``/``-separated paths even on Windows (e.g.
    ``C:/Users/alice/data.csv`` from ``QFileDialog``), so keying off ``os.sep`` alone would leak
    the full directory into the log on exactly the platform where it matters most.
    """
    if not redact_paths or not isinstance(value, str):
        return value
    if not (posixpath.isabs(value) or ntpath.isabs(value)):
        return value
    basename = value.replace("\\", "/").rsplit("/", 1)[-1]
    if not basename:
        return value
    return f"...{os.sep}{basename}"


class ContextFormatter(logging.Formatter):
    """Formats the base record plus a sanitized JSON tail from the record's ``context``."""

    def __init__(self, *, redact_paths: bool = True) -> None:
        super().__init__(
            fmt="%(asctime)s %(levelname)-5s %(name)s %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
        self._redact_paths = redact_paths

    def format(self, record: logging.LogRecord) -> str:
        base = super().format(record)
        context = getattr(record, "context", None)
        if isinstance(context, Mapping) and context:
            safe = {k: _redact(v, redact_paths=self._redact_paths) for k, v in context.items()}
            return f"{base} {json.dumps(safe, sort_keys=True, default=str)}"
        return base


class RotatingFileLogger:
    """A :class:`~importdoctor.domain.ports.Logger` bound to a stdlib logger + context."""

    def __init__(
        self,
        logger: logging.Logger,
        context: Mapping[str, object] | None = None,
    ) -> None:
        self._logger = logger
        self._context: dict[str, object] = dict(context or {})

    def _emit(self, level: int, event: str, exc_info: bool, ctx: Mapping[str, object]) -> None:
        merged = {**self._context, **ctx}
        self._logger.log(level, event, exc_info=exc_info, extra={"context": merged})

    def debug(self, event: str, **context: object) -> None:
        self._emit(logging.DEBUG, event, False, context)

    def info(self, event: str, **context: object) -> None:
        self._emit(logging.INFO, event, False, context)

    def warning(self, event: str, **context: object) -> None:
        self._emit(logging.WARNING, event, False, context)

    def error(self, event: str, **context: object) -> None:
        self._emit(logging.ERROR, event, False, context)

    def exception(self, event: str, **context: object) -> None:
        """Log at ERROR with the active exception's traceback (to file only)."""
        self._emit(logging.ERROR, event, True, context)

    def child(self, **context: object) -> RotatingFileLogger:
        """Return a logger binding additional context (e.g. a correlation id) to every record."""
        return RotatingFileLogger(self._logger, {**self._context, **context})

    def close(self) -> None:
        """Flush and close all handlers (called at shutdown)."""
        for handler in list(self._logger.handlers):
            handler.close()
            self._logger.removeHandler(handler)


def build_file_logger(
    log_dir: str | Path,
    level: str = "INFO",
    *,
    debug: bool = False,
    redact_paths: bool = True,
) -> RotatingFileLogger:
    """Configure the ``importdoctor`` root logger with a rotating file handler; never networked.

    Falls back to the OS temp directory if ``log_dir`` is not writable (spec §9 edge case), so the
    app always starts. A ``StreamHandler`` is added only in ``debug`` runs.
    """
    target = _resolve_log_dir(log_dir)
    logger = logging.getLogger(_ROOT_LOGGER_NAME)
    logger.setLevel(level.upper())
    logger.propagate = False
    # Idempotent: clear any handlers from a prior configuration in this process.
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
    file_handler = RotatingFileHandler(
        target / _LOG_FILENAME,
        maxBytes=_MAX_BYTES,
        backupCount=_BACKUP_COUNT,
        encoding="utf-8",
    )
    file_handler.setFormatter(ContextFormatter(redact_paths=redact_paths))
    logger.addHandler(file_handler)
    if debug:
        logger.addHandler(logging.StreamHandler())
    for name in _QUIET_LIBRARIES:
        logging.getLogger(name).setLevel(logging.WARNING)
    return RotatingFileLogger(logger)


def _resolve_log_dir(log_dir: str | Path) -> Path:
    target = Path(log_dir)
    try:
        target.mkdir(parents=True, exist_ok=True)
    except OSError:
        target = Path(tempfile.gettempdir()) / "ImportDoctor" / "logs"
        target.mkdir(parents=True, exist_ok=True)
    return target


def write_crash_report(
    log_dir: str | Path,
    correlation_id: str,
    error: BaseException,
    *,
    timestamp: str,
    redact_paths: bool = True,
) -> Path:
    """Write a local crash report and prune to the most recent :data:`_CRASH_RETENTION`.

    Excludes user data/file contents; only the exception type, message, and traceback are written
    (home paths in the message are redacted when enabled). ``timestamp`` is injected (UTC string)
    for determinism/testability. See spec §8.
    """
    import traceback

    crashes = Path(log_dir) / "crashes"
    crashes.mkdir(parents=True, exist_ok=True)
    report = crashes / f"crash-{timestamp}-{correlation_id}.txt"
    tb = "".join(traceback.format_exception(type(error), error, error.__traceback__))
    message = str(_redact(str(error), redact_paths=redact_paths))
    report.write_text(
        f"correlation_id: {correlation_id}\n"
        f"timestamp: {timestamp}\n"
        f"type: {type(error).__name__}\n"
        f"message: {message}\n\n"
        f"traceback:\n{tb}\n",
        encoding="utf-8",
    )
    _prune_crashes(crashes)
    return report


def _prune_crashes(crashes: Path) -> None:
    reports = sorted(crashes.glob("crash-*.txt"))
    for stale in reports[:-_CRASH_RETENTION]:
        stale.unlink(missing_ok=True)
