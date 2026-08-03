"""Validate-stage benchmark: throughput over the default rule set with an issue-count guard."""

from __future__ import annotations

from pathlib import Path

from benchmarks.datasets import generate_csv
from benchmarks.harness import Measurement, measure
from importdoctor.application.services.import_service import ImportService
from importdoctor.application.services.validation_service import ValidationService
from importdoctor.infrastructure.dataset.arrow_dataset import ArrowDatasetFactory
from importdoctor.infrastructure.registry import build_default_registry


def bench_validate(rows: int, workdir: str | Path, *, repeats: int = 3) -> Measurement:
    """Benchmark validating ``rows`` rows of dirty CSV; assert the issue count is stable.

    Raises:
        AssertionError: If the issue count varies across runs (non-determinism guard).
    """
    registry = build_default_registry()
    path = generate_csv(Path(workdir) / "validate.csv", rows)
    dataset = ImportService(registry, ArrowDatasetFactory()).open(str(path)).dataset
    service = ValidationService(registry)

    expected: int | None = None

    def run() -> None:
        nonlocal expected
        report = service.validate(dataset)
        count = len(report.issues)
        if expected is None:
            expected = count
        else:
            assert count == expected, "issue count drifted between runs"

    return measure(run, repeats=repeats)
