"""``HealthPanel``: renders a :class:`HealthScore` (overall gauge + dimension breakdown).

A dumb view — it only renders the score it is given. ``None`` overall shows **N/A** (empty
dataset / no rules run). Severity/band coloring pairs with text so meaning never depends on hue
alone (accessibility). No business logic; scoring is computed by the health service.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFormLayout, QFrame, QLabel, QVBoxLayout, QWidget

from importdoctor.domain.models.health import Band, HealthScore

_BAND_OBJECT_NAME = {
    Band.GOOD: "SeverityInfo",
    Band.FAIR: "SeverityInfo",
    Band.POOR: "SeverityWarning",
    Band.CRITICAL: "SeverityError",
}


class HealthPanel(QWidget):
    """Displays the overall health score, band, and per-dimension values."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Surface")
        layout = QVBoxLayout(self)

        self._title = QLabel("Data Health", self)
        self._title.setObjectName("PanelTitle")

        self._score_label = QLabel("N/A", self)
        self._score_label.setObjectName("HealthScoreValue")
        self._score_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._band_label = QLabel("", self)
        self._band_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._summary = QLabel("", self)
        self._summary.setObjectName("HealthSummary")

        self._dimensions = QFrame(self)
        self._dim_form = QFormLayout(self._dimensions)

        for widget in (self._title, self._score_label, self._band_label, self._summary):
            layout.addWidget(widget)
        layout.addWidget(self._dimensions)
        layout.addStretch(1)

        self.set_score(None)

    def set_score(self, score: HealthScore | None) -> None:
        """Render ``score``; ``None`` (or an N/A score) shows the empty state."""
        self._clear_dimensions()
        if score is None or score.overall is None:
            self._score_label.setText("N/A")
            self._band_label.setText("No data validated yet")
            self._band_label.setObjectName("")
            self._summary.setText("")
            return

        self._score_label.setText(f"{score.overall:.0f}")
        band = score.band or Band.for_score(score.overall)
        self._band_label.setText(band.value)
        self._band_label.setObjectName(_BAND_OBJECT_NAME[band])
        self._summary.setText(f"{score.total_issues:,} issue(s) across {score.total_rows:,} row(s)")
        for dim in score.dimensions:
            value = "N/A" if dim.value is None else f"{dim.value:.0f}"
            self._dim_form.addRow(QLabel(dim.dimension.value, self), QLabel(value, self))

    def _clear_dimensions(self) -> None:
        while self._dim_form.rowCount():
            self._dim_form.removeRow(0)
