"""UI tests for the FixPreviewDialog."""

from __future__ import annotations

from PySide6.QtWidgets import QDialog
from pytestqt.qtbot import QtBot

from importdoctor.domain.models.fix import CellEdit, Changeset, FixType
from importdoctor.domain.models.issue import CellRef
from importdoctor.ui.dialogs.fix_preview_dialog import FixPreviewDialog


def _changeset() -> Changeset:
    return Changeset(
        edits=(
            CellEdit(CellRef(0, "name"), " a ", "a", FixType.TRIM),
            CellEdit(CellRef(1, "email"), "A@B.COM", "a@b.com", FixType.REFORMAT),
        )
    )


def test_lists_changes_and_breakdown(qtbot: QtBot) -> None:
    dialog = FixPreviewDialog(_changeset(), {"whitespace.trim": 1, "normalize.email": 1})
    qtbot.addWidget(dialog)
    assert dialog._model.rowCount() == 2  # both edits shown in the before/after table
    assert "2" in dialog._summary.text()
    assert "whitespace.trim" in dialog._breakdown.text()
    assert "normalize.email" in dialog._breakdown.text()


def test_apply_accepts(qtbot: QtBot) -> None:
    dialog = FixPreviewDialog(_changeset(), {"whitespace.trim": 1})
    qtbot.addWidget(dialog)
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted


def test_cancel_rejects(qtbot: QtBot) -> None:
    dialog = FixPreviewDialog(_changeset(), {})
    qtbot.addWidget(dialog)
    dialog.reject()
    assert dialog.result() == QDialog.DialogCode.Rejected
