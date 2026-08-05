"""Fixer paired to the ``encoding.non_printable`` rule."""

from __future__ import annotations

from importdoctor.domain.models.dataset import Dataset
from importdoctor.domain.models.issue import Issue
from importdoctor.domain.rules.base import BaseFixer, Fix, FixKind, register


@register.fixer
class NonPrintableFixer(BaseFixer):
    """Proposes removing non-printable characters from a cell."""

    rule_id = "encoding.non_printable"
    kind = FixKind.NORMALIZE

    def can_fix(self, issue: Issue, dataset: Dataset) -> bool:
        ref = issue.location.as_cell_ref()
        if ref is None:
            return False
        value = dataset.get(ref.row, ref.column)
        return isinstance(value, str) and any(not ch.isprintable() for ch in value)

    def propose(self, issue: Issue, dataset: Dataset) -> Fix | None:
        ref = issue.location.as_cell_ref()
        if ref is None:
            return None
        old = dataset.get(ref.row, ref.column)
        if not isinstance(old, str):
            return None
        new = "".join(ch for ch in old if ch.isprintable())
        if new == old:
            return None
        return Fix(
            rule_id=self.rule_id,
            location=ref,
            old_value=old,
            new_value=new,
            label="Remove non-printable characters",
            confidence=1.0,
        )
