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


class HealthPanel(QFrame):
    """Displays the overall health score, band, and per-dimension values."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        # A QFrame, not a QWidget: the card styling in the theme is written as QFrame#Surface,
        # so as a plain QWidget this panel set the object name and silently got no styling —
        # which is why it read as loose text rather than a panel.
        self.setObjectName("Surface")
        layout = QVBoxLayout(self)
        layout.setSpacing(6)

        self._title = QLabel("Data Health", self)
        self._title.setObjectName("PanelTitle")
        self._title.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._score_label = QLabel("N/A", self)
        self._score_label.setObjectName("HealthScoreValue")
        self._score_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._band_label = QLabel("", self)
        self._band_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._summary = QLabel("", self)
        self._summary.setObjectName("HealthSummary")
        # The title and score centred while the summary did not, so the panel read as three
        # different alignments stacked on top of each other.
        self._summary.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._summary.setWordWrap(True)

        self._dimensions = QFrame(self)
        self._dim_form = QFormLayout(self._dimensions)
        # Hidden until there is something to show: an empty form still occupies a row and
        # rendered as a stray band under the summary.
        self._dimensions.setVisible(False)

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
        self._set_dimensions_visible(bool(score.dimensions))

    def _set_dimensions_visible(self, visible: bool) -> None:
        self._dimensions.setVisible(visible)

    def _clear_dimensions(self) -> None:
        while self._dim_form.rowCount():
            self._dim_form.removeRow(0)
        self._set_dimensions_visible(False)
