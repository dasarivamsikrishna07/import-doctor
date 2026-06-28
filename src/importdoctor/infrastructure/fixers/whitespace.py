"""Fixer paired to the ``whitespace.trim`` rule."""

from __future__ import annotations

from importdoctor.domain.models.dataset import Dataset
from importdoctor.domain.models.issue import Issue
from importdoctor.domain.rules.base import BaseFixer, Fix, FixKind, register


@register.fixer
class TrimWhitespaceFixer(BaseFixer):
    """Proposes trimming leading/trailing whitespace from a cell."""

    rule_id = "whitespace.trim"
    kind = FixKind.NORMALIZE

    def can_fix(self, issue: Issue, dataset: Dataset) -> bool:
        ref = issue.location.as_cell_ref()
        if ref is None:
            return False
        value = dataset.get(ref.row, ref.column)
        return isinstance(value, str) and value != value.strip()

    def propose(self, issue: Issue, dataset: Dataset) -> Fix | None:
        ref = issue.location.as_cell_ref()
        if ref is None:
            return None
        old = dataset.get(ref.row, ref.column)
        if not isinstance(old, str):
            return None
        new = old.strip()
        if new == old:
            return None
        return Fix(
            rule_id=self.rule_id,
            location=ref,
            old_value=old,
            new_value=new,
            label="Trim whitespace",
            confidence=1.0,
        )
