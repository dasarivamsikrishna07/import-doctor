"""Render the real screens to PNG files, offscreen.

Qt can paint a widget without a display, so this produces genuine screenshots of the actual
application on a build machine — no display server, no manual capture, and no chance of the
images drifting away from the code the way hand-taken screenshots do.

The screens are populated with representative data rather than left empty, because an empty
screen shows nothing about spacing, alignment, or how real content behaves.

Usage:  python tools/screenshots.py [output_dir]
"""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QSize

if TYPE_CHECKING:
    from PySide6.QtWidgets import QWidget

    from importdoctor.domain.models.dataset import Dataset
    from importdoctor.domain.models.health import HealthScore
    from importdoctor.domain.models.issue import Issue

_REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_REPO_ROOT / "src"))
sys.path.insert(0, str(_REPO_ROOT))

WINDOW = QSize(1180, 760)
PANEL = QSize(1000, 620)


def _sample_issues() -> list[Issue]:
    from importdoctor.domain.models.issue import Issue, Location, LocationScope, Severity

    made: list[Issue] = []
    for row in range(140):
        made.append(
            Issue(
                rule_id="whitespace.collapse_internal",
                severity=Severity.INFO,
                message="This value contains repeated spaces.",
                location=Location(LocationScope.CELL, row, "descriptor"),
            )
        )
    for row in range(38):
        made.append(
            Issue(
                rule_id="completeness.placeholder_null",
                severity=Severity.WARNING,
                message="This looks like a placeholder for a missing value rather than data.",
                location=Location(LocationScope.CELL, row, "incident_zip"),
            )
        )
    for row in (3, 11, 27):
        made.append(
            Issue(
                rule_id="validity.date_invalid",
                severity=Severity.ERROR,
                message="This date cannot exist, so it was probably mistyped.",
                location=Location(LocationScope.CELL, row, "closed_date"),
            )
        )
    for row in (5, 19):
        made.append(
            Issue(
                rule_id="validity.email_format",
                severity=Severity.WARNING,
                message="This is not a usable email address.",
                location=Location(LocationScope.CELL, row, "email"),
            )
        )
    return made


def _sample_health() -> HealthScore:
    from importdoctor.domain.models.health import Band, HealthScore

    return HealthScore(
        overall=72.5,
        band=Band.FAIR,
        dimensions=(),
        total_rows=200_000,
        total_issues=183,
        computed_at=datetime(2026, 8, 6, 9, 30).timestamp(),
        config_hash="rc1",
    )


def _sample_dataset() -> Dataset:
    from importdoctor.domain.models.column import ColumnSpec
    from importdoctor.domain.models.dataset import DatasetChunk
    from importdoctor.infrastructure.dataset.arrow_dataset import ArrowDatasetFactory

    columns = ["unique_key", "created_date", "agency", "complaint_type", "incident_zip", "email"]
    rows = [
        ["69925662", "2026-08-03T02:06:25.000", "NYPD", "Blocked Driveway", "01234", "a@b.com"],
        ["69925663", "2026-08-03T02:11:02.000", "DSNY", "Illegal Dumping", "N/A", "bad@@x.com"],
        ["69925664", "2023-02-30T09:00:00.000", "DOT", "Street  Condition", "02138", "c@d.org"],
        ["69925665", "2026-08-04T14:22:10.000", "HPD", "Heat/Hot Water", "07030", "e@f.net"],
        ["69925666", "2026-08-04T16:03:44.000", "NYPD", "Noise - Street", "10001", "g@h.io"],
    ] * 6
    sink = ArrowDatasetFactory().new_sink()
    sink.begin([ColumnSpec(name=name, index=i) for i, name in enumerate(columns)])
    sink.append_chunk(
        DatasetChunk(
            start_row=0,
            n_rows=len(rows),
            data={name: [row[i] for row in rows] for i, name in enumerate(columns)},
        )
    )
    return sink.finish()


def _save(widget: QWidget, path: Path, size: QSize) -> None:
    widget.resize(size)
    widget.show()
    from PySide6.QtWidgets import QApplication

    QApplication.processEvents()
    widget.grab().save(str(path))
    print(f"  {path.name:34} {size.width()}x{size.height()}")


def main() -> None:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else _REPO_ROOT / "docs" / "screenshots")
    out.mkdir(parents=True, exist_ok=True)

    from importdoctor.ui.app.application import ImportDoctorApp

    # Bound so the application outlives the widgets it paints.
    _app = ImportDoctorApp([])

    from importdoctor.ui.app.main_window import MainWindow
    from importdoctor.ui.dialogs.about_dialog import AboutDialog

    issues = _sample_issues()

    window = MainWindow()
    window.set_app_version("0.9.0")
    window.dashboard.set_health(_sample_health())
    window.dashboard.set_recent([])
    _save(window, out / "01-dashboard-first-run.png", WINDOW)

    from importdoctor.domain.models.session import SourceRef

    window.dashboard.set_recent(
        [
            SourceRef(
                path=r"C:\exports\nyc311.csv",
                size_bytes=175_669_413,
                mtime=1_754_400_000.0,
                format="csv",
                display_name="nyc311.csv",
            ),
            SourceRef(
                path=r"C:\exports\customers.xlsx",
                size_bytes=2_140_992,
                mtime=1_754_300_000.0,
                format="xlsx",
                display_name="customers.xlsx",
            ),
            SourceRef(
                path=r"C:\exports\vendors.json",
                size_bytes=884_112,
                mtime=1_754_200_000.0,
                format="json",
                display_name="vendors.json",
            ),
        ]
    )
    _save(window, out / "02-dashboard-recent.png", WINDOW)

    window.data_grid.set_dataset(_sample_dataset(), source_name="nyc311.csv")
    window.data_grid.highlight_issues(issues)
    window.show_screen("data")
    _save(window, out / "03-data-grid.png", WINDOW)

    window.validation.explorer.set_grouped_issues(issues)
    window.validation.on_finished(len(issues), _sample_health())
    window.show_screen("validation")
    _save(window, out / "04-validation-grouped.png", WINDOW)

    window.show_screen("rules")
    _save(window, out / "05-rule-manager.png", WINDOW)

    from importdoctor.application.quality.summary import QualitySummary

    window.quality_view.set_summary(
        QualitySummary(
            overall=72.5,
            band="Fair",
            ready=None,
            total_rows=200_000,
            total_issues=183,
            errors=3,
            warnings=40,
            infos=140,
            duplicates=0,
            missing_required=0,
            invalid_formats=2,
            normalization_opportunities=140,
        )
    )
    window.show_screen("quality")
    _save(window, out / "06-quality-dashboard.png", WINDOW)

    about = AboutDialog("0.9.0", None)
    _save(about, out / "07-about.png", QSize(560, 420))

    print(f"\nwrote {len(list(out.glob('*.png')))} screenshots to {out}")


if __name__ == "__main__":
    main()
