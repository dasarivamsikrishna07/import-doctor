"""Parse-stage benchmarks: throughput per format, with a determinism invariant check."""

from __future__ import annotations

from pathlib import Path

from benchmarks.datasets import generate_csv, generate_json, generate_xml
from benchmarks.harness import Measurement, measure
from importdoctor.application.services.import_service import ImportService
from importdoctor.infrastructure.dataset.arrow_dataset import ArrowDatasetFactory
from importdoctor.infrastructure.registry import build_default_registry

_GENERATORS = {
    "csv": generate_csv,
    "json": generate_json,
    "xml": generate_xml,
}


def _service() -> ImportService:
    return ImportService(build_default_registry(), ArrowDatasetFactory())


def bench_parse(
    fmt: str,
    rows: int,
    workdir: str | Path,
    *,
    repeats: int = 3,
) -> Measurement:
    """Benchmark parsing ``rows`` rows of ``fmt``; assert the row count is reproduced.

    Raises:
        KeyError: If ``fmt`` is not one of csv/json/xml.
        AssertionError: If the parsed row count does not match (determinism guard).
    """
    generate = _GENERATORS[fmt]
    path = generate(Path(workdir) / f"parse.{fmt}", rows)
    service = _service()

    def run() -> None:
        result = service.open(str(path))
        assert result.dataset.n_rows() == rows, "parse row count drifted"

    return measure(run, repeats=repeats)
