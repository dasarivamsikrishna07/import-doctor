"""pytest-qt tests for the HealthPanel view."""

from __future__ import annotations

from pytestqt.qtbot import QtBot

from importdoctor.domain.models.health import (
    Band,
    Dimension,
    DimensionScore,
    HealthScore,
)
from importdoctor.ui.views.health_panel import HealthPanel


def _score(overall: float) -> HealthScore:
    return HealthScore(
        overall=overall,
        band=Band.for_score(overall),
        dimensions=(
            DimensionScore(dimension=Dimension.VALIDITY, value=overall, weight=1.0, rules=()),
            DimensionScore(dimension=Dimension.COMPLETENESS, value=None, weight=1.0, rules=()),
        ),
        total_rows=1000,
        total_issues=12,
        computed_at=0.0,
        config_hash="abc",
    )


def test_empty_state_shows_na(qtbot: QtBot) -> None:
    panel = HealthPanel()
    qtbot.addWidget(panel)
    panel.set_score(None)
    assert panel._score_label.text() == "N/A"


def test_renders_good_score(qtbot: QtBot) -> None:
    panel = HealthPanel()
    qtbot.addWidget(panel)
    panel.set_score(_score(95.0))
    assert panel._score_label.text() == "95"
    assert panel._band_label.text() == Band.GOOD.value
    assert "12 issue(s)" in panel._summary.text()


def test_critical_score_uses_error_styling(qtbot: QtBot) -> None:
    panel = HealthPanel()
    qtbot.addWidget(panel)
    panel.set_score(_score(20.0))
    assert panel._band_label.text() == Band.CRITICAL.value
    assert panel._band_label.objectName() == "SeverityError"


def test_rerender_clears_previous_dimensions(qtbot: QtBot) -> None:
    panel = HealthPanel()
    qtbot.addWidget(panel)
    panel.set_score(_score(80.0))
    panel.set_score(_score(90.0))
    # Two dimensions each render one row; a re-render must not accumulate rows.
    assert panel._dim_form.rowCount() == 2
