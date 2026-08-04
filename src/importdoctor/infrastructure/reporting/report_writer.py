"""Atomic report writer — persists rendered report text via the shared ``AtomicWriter``.

Implements the domain :class:`ReportWriter` port. Reuses the exporter's atomic temp+fsync+rename
so a report write is durable and never leaves a partial file (offline, source files untouched).
"""

from __future__ import annotations

from importdoctor.infrastructure.exporters._common import AtomicWriter


class AtomicReportWriter:
    """Writes report text to disk atomically (UTF-8). Implements ``ReportWriter``."""

    def write(self, text: str, path: str, *, overwrite: bool = True) -> None:
        with AtomicWriter(path, overwrite) as handle:
            handle.write(text.encode("utf-8"))
