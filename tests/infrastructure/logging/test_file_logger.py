"""Tests for the rotating file logger, context formatting, redaction, and crash reports."""

from __future__ import annotations

import logging
from logging.handlers import HTTPHandler, RotatingFileHandler, SocketHandler
from pathlib import Path

import pytest

from importdoctor.infrastructure.logging.file_logger import (
    ContextFormatter,
    build_file_logger,
    write_crash_report,
)


@pytest.fixture(autouse=True)
def _reset_root_logger():
    yield
    root = logging.getLogger("importdoctor")
    for handler in list(root.handlers):
        handler.close()
        root.removeHandler(handler)


def _read_log(log_dir: Path) -> str:
    return (log_dir / "import-doctor.log").read_text(encoding="utf-8")


def test_logs_written_to_rotating_file(tmp_path: Path) -> None:
    logger = build_file_logger(tmp_path, "INFO")
    logger.info("validate.start", rows=1000)
    logger.close()
    text = _read_log(tmp_path)
    assert "validate.start" in text
    assert '"rows": 1000' in text


def test_only_a_file_handler_is_attached_no_network(tmp_path: Path) -> None:
    build_file_logger(tmp_path, "INFO")
    root = logging.getLogger("importdoctor")
    assert any(isinstance(h, RotatingFileHandler) for h in root.handlers)
    assert not any(isinstance(h, (SocketHandler, HTTPHandler)) for h in root.handlers)


def test_debug_flag_adds_stream_handler(tmp_path: Path) -> None:
    build_file_logger(tmp_path, "DEBUG", debug=True)
    root = logging.getLogger("importdoctor")
    assert any(type(h) is logging.StreamHandler for h in root.handlers)


def test_level_filters_records(tmp_path: Path) -> None:
    logger = build_file_logger(tmp_path, "WARNING")
    logger.info("suppressed.event")
    logger.warning("kept.event")
    logger.close()
    text = _read_log(tmp_path)
    assert "suppressed.event" not in text
    assert "kept.event" in text


def test_debug_and_error_levels(tmp_path: Path) -> None:
    logger = build_file_logger(tmp_path, "DEBUG")
    logger.debug("plan.detail", chunk=1)
    logger.error("op.error", code=42)
    logger.close()
    text = _read_log(tmp_path)
    assert "plan.detail" in text
    assert "op.error" in text
    assert '"code": 42' in text


def test_child_binds_context(tmp_path: Path) -> None:
    logger = build_file_logger(tmp_path, "INFO")
    scoped = logger.child(correlation_id="val-7", document_id="d-12")
    scoped.info("chunk.done", chunk=3)
    logger.close()
    text = _read_log(tmp_path)
    assert '"correlation_id": "val-7"' in text
    assert '"document_id": "d-12"' in text
    assert '"chunk": 3' in text


def test_exception_logs_traceback(tmp_path: Path) -> None:
    logger = build_file_logger(tmp_path, "INFO")
    try:
        raise ValueError("boom")
    except ValueError:
        logger.exception("operation.failed")
    logger.close()
    text = _read_log(tmp_path)
    assert "operation.failed" in text
    assert "ValueError: boom" in text
    assert "Traceback" in text


def test_path_redaction_in_context(tmp_path: Path) -> None:
    logger = build_file_logger(tmp_path, "INFO", redact_paths=True)
    logger.info("open.file", path="/home/alice/secret/data.csv")
    logger.close()
    text = _read_log(tmp_path)
    assert "/home/alice/secret" not in text
    assert "data.csv" in text


def test_no_redaction_when_disabled(tmp_path: Path) -> None:
    logger = build_file_logger(tmp_path, "INFO", redact_paths=False)
    logger.info("open.file", path="/home/alice/secret/data.csv")
    logger.close()
    assert "/home/alice/secret/data.csv" in _read_log(tmp_path)


def test_path_redaction_is_separator_agnostic(tmp_path: Path) -> None:
    """Both separators redact on every platform.

    Qt returns ``/``-separated paths even on Windows (``QFileDialog`` -> ``C:/Users/...``), so a
    check keyed on ``os.sep`` alone leaked the whole directory there. Regression guard.
    """
    logger = build_file_logger(tmp_path, "INFO", redact_paths=True)
    logger.info("open.forward", path="C:/Users/alice/secret/data.csv")
    logger.info("open.backward", path="C:\\Users\\alice\\secret\\data.csv")
    logger.info("open.posix", path="/home/alice/secret/data.csv")
    logger.close()
    text = _read_log(tmp_path)
    assert "alice" not in text  # no username leaks
    assert "secret" not in text  # no directory names leak
    assert text.count("data.csv") == 3  # filename is deliberately kept


def test_formatter_without_context_has_no_json_tail() -> None:
    formatter = ContextFormatter()
    record = logging.LogRecord("importdoctor", logging.INFO, "f", 1, "event.only", None, None)
    assert formatter.format(record).endswith("event.only")


def test_build_falls_back_when_log_dir_not_writable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import importdoctor.infrastructure.logging.file_logger as mod

    calls = {"n": 0}
    real_mkdir = Path.mkdir

    def flaky_mkdir(self: Path, *args: object, **kwargs: object) -> None:
        # Fail only for the requested dir; the temp fallback succeeds.
        if calls["n"] == 0 and self == tmp_path / "logs":
            calls["n"] += 1
            raise OSError("read-only filesystem")
        real_mkdir(self, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(Path, "mkdir", flaky_mkdir)
    fallback = tmp_path / "faketmp"
    monkeypatch.setattr(mod.tempfile, "gettempdir", lambda: str(fallback))
    logger = build_file_logger(tmp_path / "logs", "INFO")
    logger.info("hi")
    logger.close()
    assert (fallback / "ImportDoctor" / "logs" / "import-doctor.log").exists()


# --- crash reports ---


def test_crash_report_written_with_redaction(tmp_path: Path) -> None:
    try:
        raise RuntimeError("failed near /home/bob/data/file.csv")
    except RuntimeError as exc:
        path = write_crash_report(tmp_path, "corr-1", exc, timestamp="20260803T120000Z")
    text = path.read_text(encoding="utf-8")
    assert path.parent.name == "crashes"
    assert "RuntimeError" in text
    assert "corr-1" in text
    assert "Traceback" in text


def test_crash_reports_pruned_to_retention(tmp_path: Path) -> None:
    crashes = tmp_path / "crashes"
    crashes.mkdir()
    for i in range(25):
        (crashes / f"crash-2026080300000{i:02d}-old.txt").write_text("x", encoding="utf-8")
    try:
        raise ValueError("new")
    except ValueError as exc:
        write_crash_report(tmp_path, "corr-new", exc, timestamp="20260803T999999Z")
    remaining = list(crashes.glob("crash-*.txt"))
    assert len(remaining) == 20
    assert any("corr-new" in p.name for p in remaining)
