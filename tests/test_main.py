"""Composition-root tests (Module 40): the service graph builds and drives a full pipeline.

Runs the engine synchronously through the wired services (no Qt), so it validates that
open -> validate -> export works end-to-end with everything the composition root assembles.
"""

from __future__ import annotations

from pathlib import Path, PureWindowsPath

import pytest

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


def test_windows_uses_the_appdata_tree_not_a_unix_dot_directory(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    r"""XDG paths on Windows put data in ~/.local, outside the tree IT backs up.

    The documented log location was %LOCALAPPDATA%\ImportDoctor\logs, so a support engineer
    following the manual would not have found a customer's log file.
    """
    import sys as _sys

    from importdoctor.main import default_data_dir, default_log_dir

    monkeypatch.setattr(_sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", r"C:\Users\test\AppData\Local")
    # Compared as Windows paths so the check also runs on Linux and macOS, where the native Path
    # type would keep the backslashes of LOCALAPPDATA and join on "/".
    expected = PureWindowsPath(r"C:\Users\test\AppData\Local\ImportDoctor")
    assert PureWindowsPath(default_data_dir()) == expected
    assert PureWindowsPath(default_log_dir()) == expected / "logs"


def test_macos_uses_library_paths(monkeypatch: pytest.MonkeyPatch) -> None:
    import sys as _sys

    from importdoctor.main import default_data_dir, default_log_dir

    monkeypatch.setattr(_sys, "platform", "darwin")
    assert default_data_dir().parts[-3:] == ("Library", "Application Support", "ImportDoctor")
    assert default_log_dir().parts[-3:] == ("Library", "Logs", "ImportDoctor")


def test_linux_keeps_xdg(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    import sys as _sys

    from importdoctor.main import default_data_dir, default_log_dir

    monkeypatch.setattr(_sys, "platform", "linux")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "share"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    assert default_data_dir() == tmp_path / "share" / "ImportDoctor"
    assert default_log_dir() == tmp_path / "state" / "ImportDoctor" / "logs"
