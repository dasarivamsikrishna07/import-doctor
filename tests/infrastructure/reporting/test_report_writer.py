"""Tests for the atomic report writer."""

from __future__ import annotations

from pathlib import Path

import pytest

from importdoctor.domain.errors import ExportError
from importdoctor.infrastructure.reporting.report_writer import AtomicReportWriter


def test_writes_utf8_text(tmp_path: Path) -> None:
    out = tmp_path / "report.md"
    AtomicReportWriter().write("# Rëport\n", str(out))
    assert out.read_text(encoding="utf-8") == "# Rëport\n"


def test_overwrite_false_refuses_existing(tmp_path: Path) -> None:
    out = tmp_path / "report.md"
    out.write_text("old", encoding="utf-8")
    with pytest.raises(ExportError):
        AtomicReportWriter().write("new", str(out), overwrite=False)
    assert out.read_text(encoding="utf-8") == "old"  # untouched


def test_no_partial_file_left_on_success(tmp_path: Path) -> None:
    AtomicReportWriter().write("x", str(tmp_path / "r.md"))
    # atomic write leaves no temp files behind
    assert [p.name for p in Path(tmp_path).iterdir()] == ["r.md"]
