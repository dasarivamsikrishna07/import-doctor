"""UI tests for the QualityDashboardView."""

from __future__ import annotations

from importdoctor.application.quality.summary import QualitySummary
from importdoctor.ui.views.quality_dashboard_view import QualityDashboardView


def _summary(**overrides: object) -> QualitySummary:
    base = dict(
        overall=82.0,
        band="Fair",
        ready=True,
        total_rows=100,
        total_issues=5,
        errors=2,
        warnings=2,
        infos=1,
        duplicates=3,
        missing_required=1,
        invalid_formats=2,
        normalization_opportunities=4,
    )
    base.update(overrides)
    return QualitySummary(**base)


def test_set_summary_updates_all_metrics(qtbot) -> None:
    view = QualityDashboardView()
    qtbot.addWidget(view)
    view.set_summary(_summary())
    assert view._score.text() == "82"
    assert view._band.text() == "Fair"
    assert "Ready for import" in view.ready_text()
    assert view.value_of("errors") == "2"
    assert view.value_of("warnings") == "2"
    assert view.value_of("duplicates") == "3"
    assert view.value_of("missing_required") == "1"
    assert view.value_of("invalid_formats") == "2"
    assert view.value_of("normalization_opportunities") == "4"
    assert view.value_of("total_rows") == "100"
    assert view.value_of("total_issues") == "5"


def test_ready_chip_not_ready(qtbot) -> None:
    view = QualityDashboardView()
    qtbot.addWidget(view)
    view.set_summary(_summary(ready=False))
    assert "Not ready" in view.ready_text()


def test_na_state_when_no_health_or_template(qtbot) -> None:
    view = QualityDashboardView()
    qtbot.addWidget(view)
    view.set_summary(_summary(overall=None, band="N/A", ready=None))
    assert view._score.text() == "N/A"
    assert "No target system" in view.ready_text()


def test_large_counts_are_formatted(qtbot) -> None:
    view = QualityDashboardView()
    qtbot.addWidget(view)
    view.set_summary(_summary(total_rows=1234567))
    assert view.value_of("total_rows") == "1,234,567"


def test_a_capped_band_says_why(qtbot) -> None:
    """ "98 Fair" with no explanation reads as a bug; name the errors that capped it."""
    view = QualityDashboardView()
    qtbot.addWidget(view)
    view.set_summary(_summary(overall=98.0, band="Fair", errors=1))
    reason = view.band_reason_text()
    assert "Not export-ready" in reason
    assert "1 error must be resolved" in reason


def test_no_errors_means_no_explanation(qtbot) -> None:
    view = QualityDashboardView()
    qtbot.addWidget(view)
    view.set_summary(_summary(overall=99.0, band="Good", errors=0))
    assert view.band_reason_text() == ""
