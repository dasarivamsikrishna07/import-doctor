"""``QualityDashboardView``: a professional summary of dataset quality (Task 6).

Renders a :class:`QualitySummary` — overall health + band, a Ready-for-import chip, and a metrics
grid (errors/warnings/info, duplicates, missing required, invalid formats, normalization
opportunities, rows). Pure view: the controller computes the summary from existing results and calls
:meth:`set_summary`; nothing is validated or counted here.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from importdoctor.application.quality.summary import QualitySummary

#: Wide enough for the longest label and its number, narrow enough that the two stay a pair.
_METRICS_MAX_WIDTH = 440

# metric key -> display label, laid out in reading order.
_METRICS: tuple[tuple[str, str], ...] = (
    ("errors", "Errors"),
    ("warnings", "Warnings"),
    ("infos", "Info"),
    ("duplicates", "Duplicate rows"),
    ("missing_required", "Missing required"),
    ("invalid_formats", "Invalid formats"),
    ("normalization_opportunities", "Normalization opportunities"),
    ("total_issues", "Total issues"),
    ("total_rows", "Rows"),
)


class QualityDashboardView(QWidget):
    """Displays a :class:`QualitySummary`."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("QualityDashboard")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(16)

        heading = QLabel("Dataset Quality", self)
        heading.setObjectName("AppTitle")
        heading.setAccessibleName("Dataset quality")
        layout.addWidget(heading)

        top = QHBoxLayout()
        self._score = QLabel("N/A", self)
        self._score.setObjectName("QualityScore")
        self._score.setAccessibleName("Overall quality score")
        self._band = QLabel("", self)
        self._ready = QLabel("— No target system", self)
        self._ready.setObjectName("ReadyChip")
        top.addWidget(self._score)
        top.addWidget(self._band)
        top.addStretch(1)
        top.addWidget(self._ready)
        layout.addLayout(top)

        # A high score with a middling band needs a reason on screen. "98 Fair" with no
        # explanation reads as a bug; the errors that capped it are the explanation.
        self._band_reason = QLabel("", self)
        self._band_reason.setObjectName("BandReason")
        self._band_reason.setAccessibleName("Why this band")
        self._band_reason.setWordWrap(True)
        self._band_reason.setVisible(False)
        layout.addWidget(self._band_reason)

        # The grid used to span the whole window, so a label sat at the far left and its
        # number at the far right — over 1700px apart on a wide screen, which no one can read
        # as a pair. Bounding the block keeps each label beside its own value.
        metrics = QWidget(self)
        metrics.setObjectName("MetricsBlock")
        metrics.setMaximumWidth(_METRICS_MAX_WIDTH)
        grid = QGridLayout(metrics)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(24)
        grid.setVerticalSpacing(6)
        grid.setColumnStretch(0, 1)
        self._values: dict[str, QLabel] = {}
        for row, (key, label) in enumerate(_METRICS):
            name = QLabel(label, self)
            value = QLabel("0", self)
            value.setObjectName(f"metric_{key}")
            value.setAccessibleName(label)
            value.setAlignment(Qt.AlignmentFlag.AlignRight)
            grid.addWidget(name, row, 0)
            grid.addWidget(value, row, 1)
            self._values[key] = value

        metrics_row = QHBoxLayout()
        metrics_row.addWidget(metrics)
        metrics_row.addStretch(1)
        layout.addLayout(metrics_row)
        layout.addStretch(1)

    def set_summary(self, summary: QualitySummary) -> None:
        """Update every metric from ``summary`` (called live after each run)."""
        self._score.setText("N/A" if summary.overall is None else f"{summary.overall:.0f}")
        self._band.setText(summary.band)
        self._ready.setText(_ready_text(summary.ready))
        reason = _band_reason(summary)
        self._band_reason.setText(reason)
        self._band_reason.setVisible(bool(reason))
        counts = {
            "errors": summary.errors,
            "warnings": summary.warnings,
            "infos": summary.infos,
            "duplicates": summary.duplicates,
            "missing_required": summary.missing_required,
            "invalid_formats": summary.invalid_formats,
            "normalization_opportunities": summary.normalization_opportunities,
            "total_issues": summary.total_issues,
            "total_rows": summary.total_rows,
        }
        for key, value in counts.items():
            self._values[key].setText(f"{value:,}")

    def value_of(self, key: str) -> str:
        """The displayed text for a metric (for tests)."""
        return self._values[key].text()

    def ready_text(self) -> str:
        return self._ready.text()

    def band_reason_text(self) -> str:
        """The explanation shown under the band, or "" when none is needed."""
        return self._band_reason.text()


def _band_reason(summary: QualitySummary) -> str:
    """Why the band is what it is, when the number alone would mislead.

    An unresolved error caps the band at Fair however high the score (05-health-score.md §3),
    so without this the screen showed "98 Fair" and left the user to guess.
    """
    if summary.errors <= 0:
        return ""
    errors = "error" if summary.errors == 1 else "errors"
    return (
        f"Not export-ready: {summary.errors:,} {errors} must be resolved first. "
        f"The score counts how much of the data is clean, not whether it can be imported."
    )


def _ready_text(ready: bool | None) -> str:
    if ready is None:
        return "— No target system"
    return "✓ Ready for import" if ready else "⚠ Not ready for import"
