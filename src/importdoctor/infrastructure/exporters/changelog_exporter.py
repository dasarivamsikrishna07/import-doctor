"""Change-log sidecar writer (CSV / JSON / Markdown).

Implements the ``ChangeLogWriter`` port. Summarizes the applied changes (a
:class:`Changeset`) alongside the exported file (e.g. ``cleaned.csv`` →
``cleaned.changelog.csv``). See ``docs/03-engine/10-export-engine.md`` §12.
"""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path

from importdoctor.domain.models.export import ChangeLogFormat, ExportOptions
from importdoctor.domain.models.fix import Changeset
from importdoctor.infrastructure.exporters._common import AtomicWriter

_FIELDS = ("row", "column", "old_value", "new_value", "fix_type")


class ChangeLogExporter:
    """Writes a change-log sidecar for an export. Implements the ``ChangeLogWriter`` port."""

    def write(self, changeset: Changeset, export_path: str, options: ExportOptions) -> str:
        records: list[dict[str, object]] = [
            {
                "row": edit.ref.row,
                "column": edit.ref.column,
                "old_value": edit.old_value,
                "new_value": edit.new_value,
                "fix_type": edit.fix_type.value,
            }
            for edit in changeset.edits
        ]
        path = _sidecar_path(export_path, options.change_log_format)
        payload = _render(records, options.change_log_format)
        with AtomicWriter(path, overwrite=True) as handle:
            handle.write(payload.encode(options.encoding))
        return path


def _sidecar_path(export_path: str, fmt: ChangeLogFormat) -> str:
    suffix = {
        ChangeLogFormat.CSV: "csv",
        ChangeLogFormat.JSON: "json",
        ChangeLogFormat.MARKDOWN: "md",
    }
    base = Path(export_path)
    stem = base.name[: -len(base.suffix)] if base.suffix else base.name
    return str(base.with_name(f"{stem}.changelog.{suffix[fmt]}"))


def _render(records: list[dict[str, object]], fmt: ChangeLogFormat) -> str:
    if fmt is ChangeLogFormat.JSON:
        return json.dumps({"changes": records}, ensure_ascii=False, indent=2)
    if fmt is ChangeLogFormat.MARKDOWN:
        lines = ["# Change log", "", "| " + " | ".join(_FIELDS) + " |", "|" + "---|" * len(_FIELDS)]
        lines += ["| " + " | ".join(str(r[f]) for f in _FIELDS) + " |" for r in records]
        return "\n".join(lines) + "\n"
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(_FIELDS), lineterminator="\n")
    writer.writeheader()
    for record in records:
        writer.writerow(record)
    return buffer.getvalue()
