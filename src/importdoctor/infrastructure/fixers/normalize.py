"""Normalization fixers — one thin fixer per pure normalizer, paired by ``normalize.<key>``.

Each reads the issue's cell, applies the matching pure normalizer, and proposes a :class:`Fix`
only when the normalizer returns a confident, different value (otherwise it abstains). They carry
no logic of their own beyond delegation, so the framework's behavior lives entirely in the tested
pure normalizers. Detection (which cells to flag) is schema/type-driven by ``NormalizationService``.
"""

from __future__ import annotations

from typing import ClassVar

from importdoctor.domain.models.dataset import Dataset
from importdoctor.domain.models.issue import Issue
from importdoctor.domain.normalize.normalizers import NORMALIZERS
from importdoctor.domain.rules.base import BaseFixer, Fix, FixKind, register


class _NormalizeFixer(BaseFixer):
    """Base: apply the pure normalizer named by :attr:`key` to the issue's cell."""

    key: ClassVar[str]
    label: ClassVar[str]
    kind: ClassVar[FixKind] = FixKind.REFORMAT

    def can_fix(self, issue: Issue, dataset: Dataset) -> bool:
        return self.propose(issue, dataset) is not None

    def propose(self, issue: Issue, dataset: Dataset) -> Fix | None:
        ref = issue.location.as_cell_ref()
        if ref is None:
            return None
        value = dataset.get(ref.row, ref.column)
        if not isinstance(value, str):
            return None
        new = NORMALIZERS[self.key](value)
        if new is None or new == value:
            return None
        return Fix(
            rule_id=self.rule_id,
            location=ref,
            old_value=value,
            new_value=new,
            label=self.label,
            confidence=1.0,
        )


@register.fixer
class EmailNormalizeFixer(_NormalizeFixer):
    rule_id = "normalize.email"
    key = "email"
    label = "Normalize email"


@register.fixer
class PhoneNormalizeFixer(_NormalizeFixer):
    rule_id = "normalize.phone"
    key = "phone"
    label = "Normalize phone number"


@register.fixer
class NumberNormalizeFixer(_NormalizeFixer):
    rule_id = "normalize.number"
    key = "number"
    label = "Normalize number"


@register.fixer
class CurrencyNormalizeFixer(_NormalizeFixer):
    rule_id = "normalize.currency"
    key = "currency"
    label = "Normalize currency"


@register.fixer
class DateNormalizeFixer(_NormalizeFixer):
    rule_id = "normalize.date"
    key = "date"
    label = "Normalize date (ISO)"


@register.fixer
class TextCaseNormalizeFixer(_NormalizeFixer):
    rule_id = "normalize.case"
    key = "case"
    label = "Normalize text case"


@register.fixer
class InternalWhitespaceNormalizeFixer(_NormalizeFixer):
    rule_id = "normalize.whitespace_internal"
    key = "whitespace_internal"
    label = "Collapse internal whitespace"
