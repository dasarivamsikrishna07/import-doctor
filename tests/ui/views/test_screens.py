"""Tests for the issue explorer, validation, duplicate, rule-manager, and diff views."""

from __future__ import annotations

from pytestqt.qtbot import QtBot

from importdoctor.application.services.duplicate_service import (
    DuplicateReport,
    DuplicateStats,
)
from importdoctor.application.services.rule_config_service import RuleView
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
from importdoctor.ui.views.diff_view import DiffView
from importdoctor.ui.views.duplicate_review_view import DuplicateReviewView
from importdoctor.ui.views.issue_explorer_view import IssueExplorerView
from importdoctor.ui.views.rule_manager_view import RuleManagerView
from importdoctor.ui.views.validation_view import ValidationView


def _issue(rule_id: str, sev: Severity, msg: str, row: int) -> Issue:
    return Issue(rule_id, sev, msg, Location(LocationScope.CELL, row, "name"))


# --- Issue Explorer ---


def test_issue_explorer_sets_and_counts(qtbot: QtBot) -> None:
    view = IssueExplorerView()
    qtbot.addWidget(view)
    view.set_issues([_issue("r", Severity.ERROR, "bad", 0), _issue("r", Severity.INFO, "fyi", 1)])
    assert view.visible_count() == 2


def test_issue_explorer_append_batch(qtbot: QtBot) -> None:
    view = IssueExplorerView()
    qtbot.addWidget(view)
    view.append_batch([_issue("r", Severity.WARNING, "w", 0)])
    view.append_batch([_issue("r", Severity.WARNING, "w2", 1)])
    assert view.visible_count() == 2


def test_issue_explorer_fix_all_signal(qtbot: QtBot) -> None:
    view = IssueExplorerView()
    qtbot.addWidget(view)
    view.set_issues([_issue("r", Severity.ERROR, "bad", 0)])
    with qtbot.waitSignal(view.fixAllRequested, timeout=1000):
        view._bulk._fix_all.click()


# --- Validation View ---


def test_validation_view_lifecycle(qtbot: QtBot) -> None:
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


def test_duplicate_review_renders_groups(qtbot: QtBot) -> None:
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


def test_duplicate_review_empty(qtbot: QtBot) -> None:
    view = DuplicateReviewView()
    qtbot.addWidget(view)
    view.set_report(None)
    assert view._tree.topLevelItemCount() == 0


# --- Rule Manager ---


def _rule_view(rule_id: str, enabled: bool = True) -> RuleView:
    return RuleView(
        rule_id=rule_id,
        title=rule_id,
        description="desc",
        severity="warning",
        dimension="validity",
        scope="cell",
        enabled=enabled,
        enabled_by_default=True,
        has_fixer=False,
        params=(),
    )


def test_rule_manager_lists_and_toggles(qtbot: QtBot) -> None:
    view = RuleManagerView()
    qtbot.addWidget(view)
    view.set_rules([_rule_view("a"), _rule_view("b", enabled=False)])
    assert view._tree.topLevelItemCount() == 2
    assert view.enabled_ids() == {"a"}  # b starts unticked
    view.set_rule_enabled("a", False)
    assert view.enabled_ids() == set()


def test_rule_manager_search_hides(qtbot: QtBot) -> None:
    view = RuleManagerView()
    qtbot.addWidget(view)
    view.set_rules([_rule_view("alpha"), _rule_view("beta")])
    view._search.setText("alph")
    alpha, beta = view._tree.topLevelItem(0), view._tree.topLevelItem(1)
    assert alpha is not None and beta is not None
    assert alpha.isHidden() is False
    assert beta.isHidden() is True


# --- Diff View ---


def test_diff_view_shows_changeset(qtbot: QtBot) -> None:
    view = DiffView()
    qtbot.addWidget(view)
    changeset = Changeset(edits=(CellEdit(CellRef(0, "name"), " a ", "a", FixType.TRIM),))
    view.set_changeset(changeset)
    view.set_undo_redo_enabled(can_undo=True, can_redo=False)
    assert "1 cell edit(s)" in view._summary.text()


def test_diff_view_undo_signal(qtbot: QtBot) -> None:
    view = DiffView()
    qtbot.addWidget(view)
    view.set_undo_redo_enabled(can_undo=True, can_redo=True)
    with qtbot.waitSignal(view.undoRequested, timeout=1000):
        view._undo.click()


def test_validation_view_export_button(qtbot: QtBot) -> None:
    view = ValidationView()
    qtbot.addWidget(view)
    with qtbot.waitSignal(view.exportRequested, timeout=1000):
        view._export.click()
