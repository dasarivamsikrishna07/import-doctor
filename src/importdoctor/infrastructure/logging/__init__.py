"""Local-only logging infrastructure (rotating file logger, crash reports). No telemetry."""

from importdoctor.infrastructure.logging.file_logger import (
    ContextFormatter,
    RotatingFileLogger,
    build_file_logger,
    write_crash_report,
)

__all__ = [
    "ContextFormatter",
    "RotatingFileLogger",
    "build_file_logger",
    "write_crash_report",
]
