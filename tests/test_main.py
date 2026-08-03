"""Composition-root tests (Module 40): the service graph builds and drives a full pipeline.

Runs the engine synchronously through the wired services (no Qt), so it validates that
open -> validate -> export works end-to-end with everything the composition root assembles.
"""

from __future__ import annotations

from pathlib import Path

from importdoctor.application.services.export_service import ExportService
from importdoctor.domain.models.export import ExportOptions
from importdoctor.main import build_services, default_data_dir, default_log_dir


def _csv(tmp_path: Path) -> str:
    path = tmp_path / "people.csv"
    path.write_text('name,city\n"alice ",NYC\nbob,LA\n', encoding="utf-8")
    return str(path)


def test_build_services_wires_graph(tmp_path: Path) -> None:
    services = build_services(data_dir=tmp_path / "data", log_dir=tmp_path / "logs")
    try:
        assert services.imports is not None
        assert services.validation is not None
        assert services.sessions is not None
        assert services.recovery is not None
        assert services.licenses.is_pro() is False  # Free by default
        assert services.plugin_records == ()  # no third-party plugins installed
        assert (tmp_path / "data").exists()
    finally:
        services.logger.close()


def test_end_to_end_open_validate_export(tmp_path: Path) -> None:
    services = build_services(data_dir=tmp_path / "data", log_dir=tmp_path / "logs")
    try:
        result = services.imports.open(_csv(tmp_path))
        assert result.dataset.n_rows() == 2

        report = services.validation.validate(result.dataset)
        # "alice " has trailing whitespace -> at least one issue.
        assert len(report.issues) >= 1

        out = tmp_path / "clean.csv"
        ExportService(services.registry).export(
            result.dataset, str(out), ExportOptions(format_id="csv", overwrite=True)
        )
        assert out.exists()
        assert "name,city" in out.read_text(encoding="utf-8")
    finally:
        services.logger.close()


def test_default_dirs_are_absolute() -> None:
    assert default_data_dir().is_absolute()
    assert default_log_dir().is_absolute()
    assert default_log_dir().name == "logs"
