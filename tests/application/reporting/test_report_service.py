"""Tests for ReportService: assembly, determinism, no-mutation, cancellation, and export."""

from __future__ import annotations

import pytest

from importdoctor.application.engine.rule_engine import ValidationReport
from importdoctor.application.reporting.markdown_report_renderer import MarkdownReportRenderer
from importdoctor.application.reporting.report_service import ReportContext, ReportService
from importdoctor.domain.errors import OperationCancelled, UnsupportedFormatError
from importdoctor.domain.models.export import ExportResult, ExportStats
from importdoctor.domain.models.health import Band, Dimension, HealthScore
from importdoctor.domain.models.issue import Issue, Location, LocationScope, Severity
from importdoctor.domain.models.parsing import ParseResult, ParseStats
from importdoctor.domain.models.rule_result import RuleResult
from importdoctor.domain.models.session import ParseOptions
from tests.fakes.fake_dataset import FakeDataset

_AT = 1_700_000_000.0  # fixed timestamp so output is reproducible


class _RecordingWriter:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, bool]] = []

    def write(self, text: str, path: str, *, overwrite: bool = True) -> None:
        self.calls.append((text, path, overwrite))


class _AlwaysCancel:
    def is_cancelled(self) -> bool:
        return True

    def cancel(self) -> None:
        pass


def _dataset() -> FakeDataset:
    return FakeDataset(["name", "email"], [["alice", "a@x.com"], ["bob", ""], ["carol", "c@x.com"]])


def _validation() -> ValidationReport:
    issues = (
        Issue("whitespace.trim", Severity.WARNING, "w", Location(LocationScope.CELL, 0, "name")),
        Issue(
            "completeness.required_missing",
            Severity.ERROR,
            "missing",
            Location(LocationScope.CELL, 1, "email"),
        ),
    )
    results = (
        RuleResult(
            rule_id="whitespace.trim",
            dimension=Dimension.VALIDITY,
            passed=2,
            warnings=1,
            failures=0,
            affected_rows=1,
            evaluated_rows=3,
        ),
    )
    return ValidationReport(issues=issues, rule_results=results)


def _health() -> HealthScore:
    return HealthScore(
        overall=82.0,
        band=Band.FAIR,
        dimensions=(),
        total_rows=3,
        total_issues=2,
        computed_at=_AT,
        config_hash="cfg",
    )


def _context(**overrides: object) -> ReportContext:
    base = {
        "dataset": _dataset(),
        "source_name": "people.csv",
        "app_version": "1.2.3",
        "validation": _validation(),
        "health": _health(),
    }
    base.update(overrides)
    return ReportContext(**base)  # type: ignore[arg-type]


def _service(writer: _RecordingWriter | None = None) -> ReportService:
    return ReportService([MarkdownReportRenderer()], writer or _RecordingWriter())


def test_build_report_captures_all_sections() -> None:
    report = _service().build_report(_context(), _AT)
    assert report.dataset.name == "people.csv"
    assert report.dataset.row_count == 3
    assert report.dataset.column_count == 2
    # email column has one blank -> non_empty 2, empty 1
    email = next(c for c in report.dataset.columns if c.name == "email")
    assert (email.non_empty, email.empty) == (2, 1)
    assert report.total_issues == 2
    counts = {c.severity: c.count for c in report.severity_counts}
    assert counts["warning"] == 1 and counts["error"] == 1
    assert report.rule_summary[0].rule_id == "whitespace.trim"
    assert report.health is not None and report.health.overall == 82.0
    assert report.app_version == "1.2.3"


def test_build_report_is_deterministic() -> None:
    service = _service()
    assert service.build_report(_context(), _AT) == service.build_report(_context(), _AT)


def test_generate_is_reproducible_text() -> None:
    service = _service()
    first = service.generate(_context(), "markdown", _AT).text
    second = service.generate(_context(), "markdown", _AT).text
    assert first == second
    assert "# Data Quality Report" in first


def test_build_report_does_not_mutate_dataset() -> None:
    dataset = _dataset()
    snapshot = [[dataset.get(r, c) for c in ("name", "email")] for r in range(dataset.n_rows())]
    _service().build_report(_context(dataset=dataset), _AT)
    after = [[dataset.get(r, c) for c in ("name", "email")] for r in range(dataset.n_rows())]
    assert snapshot == after
    assert dataset.n_rows() == 3


def test_export_writes_via_writer() -> None:
    writer = _RecordingWriter()
    path = _service(writer).export("/out/report.md", _context(), "markdown", _AT)
    assert path == "/out/report.md"
    assert len(writer.calls) == 1
    text, dest, overwrite = writer.calls[0]
    assert dest == "/out/report.md" and overwrite is True
    assert "## Statistics" in text


def test_unknown_format_raises() -> None:
    with pytest.raises(UnsupportedFormatError):
        _service().generate(_context(), "pdf", _AT)


def test_cancellation_raises_and_writes_nothing() -> None:
    writer = _RecordingWriter()
    with pytest.raises(OperationCancelled):
        _service(writer).export("/out/r.md", _context(), "markdown", _AT, cancel=_AlwaysCancel())
    assert writer.calls == []


def test_formats_lists_registered_renderers() -> None:
    assert _service().formats() == ("markdown",)


def test_generate_emits_progress() -> None:
    ticks: list[int] = []
    _service().generate(_context(), "markdown", _AT, on_progress=ticks.append)
    assert ticks == [10, 60, 100]


def test_minimal_context_has_empty_sections() -> None:
    # No validation / health / import / export -> those sections are empty/None but render fine.
    report = _service().build_report(
        ReportContext(dataset=_dataset(), source_name="", app_version="0.0.0"), _AT
    )
    assert report.rule_summary == ()
    assert report.health is None
    assert report.import_info is None and report.export_info is None
    assert report.total_issues == 0
    text = (
        _service()
        .generate(
            ReportContext(dataset=_dataset(), source_name="", app_version="0.0.0"), "markdown", _AT
        )
        .text
    )
    assert "## Health Score" not in text  # omitted when no health available
    assert "_No export has been performed yet._" in text


def test_import_and_export_sections_populated() -> None:
    parse_result = ParseResult(
        dataset=_dataset(),
        effective_options=ParseOptions(format_id="csv", encoding="utf-8", delimiter=","),
        stats=ParseStats(
            rows_emitted=3, rows_skipped=0, columns=2, bytes_read=42, encoding_used="utf-8"
        ),
    )
    export_result = ExportResult(
        path="/out/clean.csv",
        stats=ExportStats(rows_written=3, columns_written=2, bytes_written=99, sanitized_cells=1),
    )
    report = _service().build_report(
        _context(parse_result=parse_result, export_result=export_result, export_format_id="csv"),
        _AT,
    )
    assert report.import_info is not None and report.import_info.format_id == "csv"
    assert report.import_info.encoding == "utf-8"
    assert report.export_info is not None and report.export_info.sanitized_cells == 1
