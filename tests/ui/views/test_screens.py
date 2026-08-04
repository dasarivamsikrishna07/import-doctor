"""Tests for the issue explorer, validation, duplicate, rule-manager, and diff views."""

from __future__ import annotations

from importdoctor.application.services.duplicate_service import (
    DuplicateReport,
    DuplicateStats,
)
from importdoctor.domain.models.duplicates import (
    DuplicateGroup,
    DuplicateMember,
    MatchKind,
)
from importdoctor.domain.models.fix import CellEdit, Changeset, FixType
from importdoctor.domain.models.health import Band, Dimension, DimensionScore, HealthScore
from importdoctor.domain.models.issue import (
    CellRef,
    Issue,
    Location,
    LocationScope,
    Severity,
)
from importdoctor.domain.rules.base import RuleMetadata, RuleScope
from importdoctor.ui.views.diff_view import DiffView
from importdoctor.ui.views.duplicate_review_view import DuplicateReviewView
from importdoctor.ui.views.issue_explorer_view import IssueExplorerView
from importdoctor.ui.views.rule_manager_view import RuleManagerView
from importdoctor.ui.views.validation_view import ValidationView


def _issue(rule_id: str, sev: Severity, msg: str, row: int) -> Issue:
    return Issue(rule_id, sev, msg, Location(LocationScope.CELL, row, "name"))


# --- Issue Explorer ---


def test_issue_explorer_sets_and_counts(qtbot) -> None:
    view = IssueExplorerView()
    qtbot.addWidget(view)
    view.set_issues([_issue("r", Severity.ERROR, "bad", 0), _issue("r", Severity.INFO, "fyi", 1)])
    assert view.visible_count() == 2


def test_issue_explorer_append_batch(qtbot) -> None:
    view = IssueExplorerView()
    qtbot.addWidget(view)
    view.append_batch([_issue("r", Severity.WARNING, "w", 0)])
    view.append_batch([_issue("r", Severity.WARNING, "w2", 1)])
    assert view.visible_count() == 2


def test_issue_explorer_fix_all_signal(qtbot) -> None:
    view = IssueExplorerView()
    qtbot.addWidget(view)
    view.set_issues([_issue("r", Severity.ERROR, "bad", 0)])
    with qtbot.waitSignal(view.fixAllRequested, timeout=1000):
        view._bulk._fix_all.click()


# --- Validation View ---


def test_validation_view_lifecycle(qtbot) -> None:
    view = ValidationView()
    qtbot.addWidget(view)
    view.start()
    view.on_progress(50)
    view.on_batch([_issue("r", Severity.ERROR, "bad", 0)])
    score = HealthScore(
        overall=88.0,
        band=Band.FAIR,
        dimensions=(DimensionScore(Dimension.VALIDITY, 88.0, 1.0, ()),),
        total_rows=10,
        total_issues=1,
        computed_at=0.0,
        config_hash="x",
    )
    view.on_finished(total_issues=1, health=score)
    assert view.explorer.visible_count() == 1


# --- Duplicate Review ---


def test_duplicate_review_renders_groups(qtbot) -> None:
    view = DuplicateReviewView()
    qtbot.addWidget(view)
    group = DuplicateGroup(
        group_id="g1",
        kind=MatchKind.EXACT,
        key_columns=("email",),
        representative=0,
        members=(DuplicateMember(0, 1.0), DuplicateMember(5, 1.0)),
        confidence=1.0,
        rule_id="uniqueness.duplicate_key",
    )
    report = DuplicateReport(groups=(group,), stats=DuplicateStats(100, 1, 1))
    view.set_report(report)
    assert view._tree.topLevelItemCount() == 1


def test_duplicate_review_empty(qtbot) -> None:
    view = DuplicateReviewView()
    qtbot.addWidget(view)
    view.set_report(None)
    assert view._tree.topLevelItemCount() == 0


# --- Rule Manager ---


def _meta(rule_id: str, enabled: bool = True) -> RuleMetadata:
    return RuleMetadata(
        rule_id=rule_id,
        title=rule_id,
        category=RuleScope.CELL,
        dimension=Dimension.VALIDITY,
        default_severity=Severity.WARNING,
        description="desc",
        default_enabled=enabled,
    )


def test_rule_manager_lists_and_toggles(qtbot) -> None:
    view = RuleManagerView()
    qtbot.addWidget(view)
    view.set_rules([_meta("a"), _meta("b", enabled=False)])
    assert view._tree.topLevelItemCount() == 2
    from PySide6.QtCore import Qt

    item = view._tree.topLevelItem(0)
    with qtbot.waitSignal(view.ruleToggled, timeout=1000) as blocker:
        item.setCheckState(0, Qt.CheckState.Unchecked)
    assert blocker.args == ["a", False]


def test_rule_manager_search_hides(qtbot) -> None:
    view = RuleManagerView()
    qtbot.addWidget(view)
    view.set_rules([_meta("alpha"), _meta("beta")])
    view._search.setText("alph")
    assert view._tree.topLevelItem(0).isHidden() is False
    assert view._tree.topLevelItem(1).isHidden() is True


# --- Diff View ---


def test_diff_view_shows_changeset(qtbot) -> None:
    view = DiffView()
    qtbot.addWidget(view)
    changeset = Changeset(edits=(CellEdit(CellRef(0, "name"), " a ", "a", FixType.TRIM),))
    view.set_changeset(changeset)
    view.set_undo_redo_enabled(can_undo=True, can_redo=False)
    assert "1 cell edit(s)" in view._summary.text()


def test_diff_view_undo_signal(qtbot) -> None:
    view = DiffView()
    qtbot.addWidget(view)
    view.set_undo_redo_enabled(can_undo=True, can_redo=True)
    with qtbot.waitSignal(view.undoRequested, timeout=1000):
        view._undo.click()


def test_validation_view_export_button(qtbot) -> None:
    view = ValidationView()
    qtbot.addWidget(view)
    with qtbot.waitSignal(view.exportRequested, timeout=1000):
        view._export.click()
