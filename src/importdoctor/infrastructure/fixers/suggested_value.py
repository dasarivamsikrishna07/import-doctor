"""One fixer shape for every rule whose repair is a literal replacement value.

A rule that can name the corrected value has already done the work: ``whitespace.nbsp`` knows
the string with ordinary spaces, ``validity.date_format`` knows the ISO form. It puts that in
``Issue.suggested_fix.preview_value``, and this fixer applies it. Writing twenty-odd
near-identical fixers by hand would duplicate the rules' logic and let the two drift apart —
the preview the user is shown and the value they get must be the same thing by construction.

A rule needing genuine repair logic of its own (a lookup, a merge) still ships a bespoke fixer;
this only covers the ones where the answer is already computed.
"""

from __future__ import annotations

from importdoctor.domain.models.dataset import Dataset
from importdoctor.domain.models.issue import CellRef, Issue
from importdoctor.domain.rules.base import BaseFixer, Fix, FixKind, register
from importdoctor.domain.types import CellValue


class SuggestedValueFixer(BaseFixer):
    """Applies the value the paired rule already put in its ``FixSuggestion``."""

    rule_id = ""
    kind = FixKind.NORMALIZE

    def can_fix(self, issue: Issue, dataset: Dataset) -> bool:
        return self._target(issue, dataset) is not None

    def propose(self, issue: Issue, dataset: Dataset) -> Fix | None:
        target = self._target(issue, dataset)
        if target is None:
            return None
        ref, old, new = target
        suggestion = issue.suggested_fix
        label = suggestion.label if suggestion is not None else "Apply suggested value"
        return Fix(
            rule_id=self.rule_id,
            location=ref,
            old_value=old,
            new_value=new,
            label=label,
            confidence=1.0,
        )

    def _target(
        self, issue: Issue, dataset: Dataset
    ) -> tuple[CellRef, CellValue, CellValue] | None:
        """The cell, its current value, and the replacement — or ``None`` if not applicable."""
        suggestion = issue.suggested_fix
        if suggestion is None or suggestion.preview_value is None:
            return None
        ref = issue.location.as_cell_ref()
        if ref is None:
            return None
        old = dataset.get(ref.row, ref.column)
        new = suggestion.preview_value
        if old == new:
            return None  # already correct — applying it would be a no-op edit in the journal
        return ref, old, new


#: Rules whose fix is exactly "use the value the rule already computed", with the change kind
#: the diff view colours by. Registered here rather than as twenty-odd near-identical modules.
_SUGGESTED_VALUE_FIXERS: tuple[tuple[str, FixKind], ...] = (
    ("casing.email_lowercase", FixKind.NORMALIZE),
    ("completeness.null_vs_empty", FixKind.REPLACE),
    ("completeness.placeholder_null", FixKind.REPLACE),
    ("consistency.value_canonicalize", FixKind.NORMALIZE),
    ("encoding.line_break_in_cell", FixKind.NORMALIZE),
    ("encoding.mojibake", FixKind.REPLACE),
    ("encoding.unicode_normalize", FixKind.NORMALIZE),
    ("encoding.zero_width", FixKind.NORMALIZE),
    ("validity.boolean_format", FixKind.REFORMAT),
    ("validity.charset_constraint", FixKind.NORMALIZE),
    ("validity.currency_cleanup", FixKind.REFORMAT),
    ("validity.date_format", FixKind.REFORMAT),
    ("validity.email_format", FixKind.REPLACE),
    ("validity.enum_allowed_values", FixKind.REPLACE),
    ("validity.length_constraint", FixKind.REFORMAT),
    ("validity.number_cleanup", FixKind.REFORMAT),
    ("validity.precision_overflow", FixKind.REFORMAT),
    ("validity.scientific_notation", FixKind.REFORMAT),
    ("validity.time_format", FixKind.REFORMAT),
    ("validity.url_format", FixKind.NORMALIZE),
    ("whitespace.collapse_internal", FixKind.NORMALIZE),
    ("whitespace.nbsp", FixKind.NORMALIZE),
)

for _rule_id, _kind in _SUGGESTED_VALUE_FIXERS:
    register.fixer(
        type(
            f"{_rule_id.replace('.', '_').title().replace('_', '')}Fixer",
            (SuggestedValueFixer,),
            {"rule_id": _rule_id, "kind": _kind},
        )
    )
