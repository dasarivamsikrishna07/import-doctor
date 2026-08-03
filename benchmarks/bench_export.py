"""Export-stage benchmark: streaming CSV export throughput."""

from __future__ import annotations

from pathlib import Path

from benchmarks.datasets import generate_csv
from benchmarks.harness import Measurement, measure
from importdoctor.application.services.export_service import ExportService
from importdoctor.application.services.import_service import ImportService
from importdoctor.domain.models.export import ExportOptions
from importdoctor.infrastructure.dataset.arrow_dataset import ArrowDatasetFactory
from importdoctor.infrastructure.registry import build_default_registry


def bench_export_csv(rows: int, workdir: str | Path, *, repeats: int = 3) -> Measurement:
    """Benchmark exporting ``rows`` rows to CSV (streaming, atomic write)."""
    registry = build_default_registry()
    src = generate_csv(Path(workdir) / "export_src.csv", rows)
    dataset = ImportService(registry, ArrowDatasetFactory()).open(str(src)).dataset
    service = ExportService(registry)
    out = Path(workdir) / "export_out.csv"
    options = ExportOptions(format_id="csv", overwrite=True)  # re-run to the same path each repeat

    def run() -> None:
        service.export(dataset, str(out), options)

    return measure(run, repeats=repeats)
