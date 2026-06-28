"""Export use case: resolve the exporter, write atomically, optionally emit a change-log.

Qt-free; depends on a :class:`RuleRegistry` (exporter lookup) and an optional
:class:`ChangeLogWriter` (injected; concrete adapter in infrastructure). See
``docs/03-engine/10-export-engine.md``.
"""

from __future__ import annotations

import dataclasses

from importdoctor.application.tasks.cancellation import NullCancellationToken
from importdoctor.domain.errors import UnsupportedFormatError, ValidationError
from importdoctor.domain.models.dataset import Dataset
from importdoctor.domain.models.export import ExportOptions, ExportResult
from importdoctor.domain.models.fix import Changeset
from importdoctor.domain.ports import (
    CancellationToken,
    ChangeLogWriter,
    ProgressFn,
    RuleRegistry,
)


class ExportService:
    """Streams a dataset to a file via the registered exporter for the requested format."""

    def __init__(
        self, registry: RuleRegistry, change_log_writer: ChangeLogWriter | None = None
    ) -> None:
        self._registry = registry
        self._change_log_writer = change_log_writer

    def export(
        self,
        dataset: Dataset,
        path: str,
        options: ExportOptions,
        cancel: CancellationToken | None = None,
        on_progress: ProgressFn | None = None,
        changeset: Changeset | None = None,
    ) -> ExportResult:
        """Export ``dataset`` to ``path``; emit a change-log sidecar if requested."""
        exporter = self._registry.exporter_for(options.format_id)
        if exporter is None:
            raise UnsupportedFormatError(
                f"No exporter is available for format {options.format_id!r}.",
            )
        if not exporter.supports(options):
            raise ValidationError("The selected export options are not supported for this format.")
        result = exporter.export(
            dataset, path, options, cancel or NullCancellationToken(), on_progress
        )
        if (
            options.emit_change_log
            and changeset is not None
            and self._change_log_writer is not None
        ):
            change_log_path = self._change_log_writer.write(changeset, path, options)
            result = dataclasses.replace(result, change_log_path=change_log_path)
        return result
