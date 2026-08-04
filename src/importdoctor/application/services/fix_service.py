"""Fix use case: propose, preview, apply (commit), and undo/redo repairs.

``FixService`` pairs issues to fixers via the registry, builds a non-mutating
:class:`FixPreview` (a structured changeset + affected counts), and on ``apply`` captures the
current cell values, builds a reversible :class:`EditCommand`, and commits it to the
:class:`CommandStack`. The source file is never touched (see
``docs/03-engine/06-fix-engine.md``).

NOTE (simplification): the separate ``StagingDataset`` from the fix-engine doc is collapsed
into the dataset's own staging overlay (``Dataset.set``), which the domain model already
defines as staging-only. Preview does not stage; ``apply`` mutates and records.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from importdoctor.application.commands.command_stack import CommandStack
from importdoctor.domain.commands import DropRowsCommand, EditCommand
from importdoctor.domain.errors import FixError
from importdoctor.domain.models.dataset import Dataset
from importdoctor.domain.models.fix import CellEdit, Changeset, FixType
from importdoctor.domain.models.issue import Issue
from importdoctor.domain.ports import RuleRegistry
from importdoctor.domain.rules.base import Fix, FixKind

_KIND_TO_TYPE: Mapping[FixKind, FixType] = {
    FixKind.NORMALIZE: FixType.REFORMAT,
    FixKind.REFORMAT: FixType.REFORMAT,
    FixKind.FILL: FixType.FILL,
    FixKind.REPLACE: FixType.REPLACE,
    FixKind.DROP_ROW: FixType.CLEAR,
    FixKind.DEDUPLICATE: FixType.DEDUPE,
    FixKind.CUSTOM: FixType.EDIT,
}


@dataclass(frozen=True, slots=True)
class FixPreview:
    """A non-committed summary of a proposed fix (what Apply would change)."""

    label: str
    changeset: Changeset
    affected_cells: int
    affected_rows: int
    per_rule: Mapping[str, int]


class FixService:
    """Proposes, previews, applies, and reverts fixes for a dataset."""

    def __init__(self, dataset: Dataset, registry: RuleRegistry) -> None:
        self._dataset = dataset
        self._registry = registry
        self._stack = CommandStack(dataset)

    # --- proposing / previewing ---
    def auto_fix(self, issue: Issue) -> FixPreview:
        """Build a preview for a single issue.

        Raises:
            FixError: If the issue has no paired fixer or cannot be fixed.
        """
        fixer = self._registry.fixer_for(issue.rule_id)
        if fixer is None or not fixer.can_fix(issue, self._dataset):
            raise FixError("No automatic fix is available for this issue.")
        fix = fixer.propose(issue, self._dataset)
        if fix is None:
            raise FixError("No automatic fix is available for this issue.")
        return self._build_preview([fix], fixer.kind, fix.label)

    def bulk_fix(self, rule_id: str, issues: Sequence[Issue]) -> FixPreview:
        """Build a preview applying the rule's fixer to all matching issues.

        Raises:
            FixError: If the rule has no paired fixer.
        """
        fixer = self._registry.fixer_for(rule_id)
        if fixer is None:
            raise FixError(f"No automatic fix is available for rule {rule_id!r}.")
        fixes = list(fixer.propose_bulk(issues, self._dataset))
        label = f"{fixer.__class__.__name__}: {len(fixes)} cell(s)"
        if fixes:
            label = f"{fixes[0].label} ({len(fixes)} cell(s))"
        return self._build_preview(fixes, fixer.kind, label)

    def _build_preview(self, fixes: Sequence[Fix], kind: FixKind, label: str) -> FixPreview:
        fix_type = _KIND_TO_TYPE[kind]
        by_ref: dict[tuple[int, str], Fix] = {}
        per_rule: dict[str, int] = {}
        for fix in fixes:
            by_ref[fix.location.row, fix.location.column] = fix
        for fix in by_ref.values():
            per_rule[fix.rule_id] = per_rule.get(fix.rule_id, 0) + 1
        edits = tuple(
            sorted(
                (
                    CellEdit(
                        ref=fix.location,
                        old_value=fix.old_value,
                        new_value=fix.new_value,
                        fix_type=fix_type,
                    )
                    for fix in by_ref.values()
                ),
                key=lambda e: (e.ref.row, e.ref.column),
            )
        )
        changeset = Changeset(edits=edits)
        return FixPreview(
            label=label,
            changeset=changeset,
            affected_cells=len(edits),
            affected_rows=changeset.affected_rows(),
            per_rule=per_rule,
        )

    def preview_from_fixes(
        self, fixes: Sequence[Fix], kind: FixKind = FixKind.CUSTOM, label: str = "Fix"
    ) -> FixPreview:
        """Build a preview from externally-produced fixes (e.g. schema-default fills)."""
        return self._build_preview(list(fixes), kind, label)

    def drop_rows(self, rows: Sequence[int], label: str | None = None) -> bool:
        """Remove ``rows`` (visible indices) as one reversible command. ``False`` if empty."""
        unique = sorted(set(rows))
        if not unique:
            return False
        text = label or f"Remove {len(unique)} row(s)"
        self._stack.commit(DropRowsCommand(label=text, rows=tuple(unique)))
        return True

    # --- committing / history ---
    def apply(self, preview: FixPreview) -> bool:
        """Commit a preview as one reversible command. Returns ``False`` if it was a no-op."""
        edits: list[CellEdit] = []
        for edit in preview.changeset.edits:
            current = self._dataset.get(edit.ref.row, edit.ref.column)
            if current == edit.new_value:
                continue
            edits.append(
                CellEdit(
                    ref=edit.ref,
                    old_value=current,
                    new_value=edit.new_value,
                    fix_type=edit.fix_type,
                )
            )
        if not edits:
            return False
        self._stack.commit(EditCommand(label=preview.label, edits=tuple(edits)))
        return True

    def cell_edit_journal(self) -> tuple[CellEdit, ...]:
        """The committed cell edits, oldest first (for session persistence)."""
        edits: list[CellEdit] = []
        for command in self._stack.applied():
            edits.extend(command.to_changeset().edits)
        return tuple(edits)

    def seed_journal(self, edits: Sequence[CellEdit]) -> None:
        """Rehydrate history from a restored session's journal (edits already on staging)."""
        if edits:
            self._stack.seed(EditCommand(label="Restored session", edits=tuple(edits)))
        self._stack.mark_saved()

    def undo(self) -> bool:
        return self._stack.undo() is not None

    def redo(self) -> bool:
        return self._stack.redo() is not None

    def jump_to(self, index: int) -> None:
        self._stack.jump_to(index)

    def can_undo(self) -> bool:
        return self._stack.can_undo()

    def can_redo(self) -> bool:
        return self._stack.can_redo()

    def history(self) -> tuple[str, ...]:
        return self._stack.labels()

    def is_dirty(self) -> bool:
        return self._stack.is_dirty()

    def mark_saved(self) -> None:
        self._stack.mark_saved()
