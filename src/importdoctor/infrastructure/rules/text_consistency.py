"""Whitespace, encoding, and casing rules (catalog §4.1 and §4.2).

These are the problems that survive a copy-paste and then break an exact-match join: a
non-breaking space that looks identical to a space, a zero-width character with no appearance
at all, text decoded with the wrong codec, and the same value written in three different cases.
Every rule here proposes an exact replacement, because in each case the correct value is
unambiguous.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import cast
from unicodedata import normalize

from importdoctor.domain.models.dataset import DatasetChunk
from importdoctor.domain.models.health import Dimension
from importdoctor.domain.models.issue import (
    FixSuggestion,
    Issue,
    Location,
    LocationScope,
    Severity,
)
from importdoctor.domain.rules import predicates as p
from importdoctor.domain.rules.base import (
    BaseAccumulatingRule,
    BaseRule,
    CellUnit,
    ParamSpec,
    RuleContext,
    RuleMetadata,
    RuleScope,
    WorkUnit,
    register,
)
from importdoctor.infrastructure.rules import _params

#: Casing styles the normalize rule can apply.
_CASING_STYLES = ("lower", "upper", "title")


def _text_cell(unit: WorkUnit, ctx: RuleContext) -> CellUnit | None:
    """The cell to inspect, or ``None`` when this unit is out of scope or not text."""
    if not isinstance(unit, CellUnit) or not _params.in_scope(unit, ctx):
        return None
    return unit if isinstance(unit.value, str) and unit.value else None


def _suggest(rule_id: str, label: str, value: str) -> FixSuggestion:
    return FixSuggestion(fixer_id=rule_id, label=label, preview_value=value)


@register.rule
class CollapseInternalWhitespaceRule(BaseRule):
    """Flags runs of internal whitespace."""

    metadata = RuleMetadata(
        rule_id="whitespace.collapse_internal",
        title="Repeated spaces inside a value",
        category=RuleScope.CELL,
        dimension=Dimension.CONSISTENCY,
        default_severity=Severity.INFO,
        description="Detects runs of spaces or tabs inside a value.",
        param_schema={"columns": ParamSpec(type=tuple, default=(), label="Columns")},
        has_fixer=True,
    )

    def targets_column(self, column: str, ctx: RuleContext) -> bool:
        configured = _params.columns(ctx)
        return not configured or column in configured

    def evaluate(self, unit: WorkUnit, ctx: RuleContext) -> Iterator[Issue]:
        cell = _text_cell(unit, ctx)
        if cell is None:
            return
        text = cast(str, cell.value)
        collapsed = " ".join(text.split())
        if collapsed == text.strip() and "  " not in text and "\t" not in text:
            return
        if collapsed == text:
            return
        yield Issue(
            rule_id=self.rule_id,
            severity=self.metadata.default_severity,
            message="This value contains repeated spaces.",
            location=Location(LocationScope.CELL, cell.row, cell.column),
            suggested_fix=_suggest(self.rule_id, "Collapse the spaces", collapsed),
        )


@register.rule
class NonBreakingSpaceRule(BaseRule):
    """Flags unicode spaces masquerading as ordinary spaces."""

    metadata = RuleMetadata(
        rule_id="whitespace.nbsp",
        title="Non-breaking space",
        category=RuleScope.CELL,
        dimension=Dimension.CONSISTENCY,
        default_severity=Severity.WARNING,
        description="Detects non-breaking and other unicode spaces that break exact matching.",
        param_schema={"columns": ParamSpec(type=tuple, default=(), label="Columns")},
        has_fixer=True,
    )

    def targets_column(self, column: str, ctx: RuleContext) -> bool:
        configured = _params.columns(ctx)
        return not configured or column in configured

    def evaluate(self, unit: WorkUnit, ctx: RuleContext) -> Iterator[Issue]:
        cell = _text_cell(unit, ctx)
        if cell is None:
            return
        text = cast(str, cell.value)
        if not p.has_unicode_space(text):
            return
        yield Issue(
            rule_id=self.rule_id,
            severity=self.metadata.default_severity,
            message=(
                "This value contains a space-like character that is not a space, so exact "
                "matches against it will fail."
            ),
            location=Location(LocationScope.CELL, cell.row, cell.column),
            suggested_fix=_suggest(
                self.rule_id, "Use ordinary spaces", p.replace_unicode_spaces(text)
            ),
        )


@register.rule
class ZeroWidthRule(BaseRule):
    """Flags zero-width characters, which are invisible but change the value."""

    metadata = RuleMetadata(
        rule_id="encoding.zero_width",
        title="Invisible character",
        category=RuleScope.CELL,
        dimension=Dimension.CONSISTENCY,
        default_severity=Severity.INFO,
        description="Detects zero-width characters that make identical-looking values differ.",
        param_schema={"columns": ParamSpec(type=tuple, default=(), label="Columns")},
        has_fixer=True,
    )

    def targets_column(self, column: str, ctx: RuleContext) -> bool:
        configured = _params.columns(ctx)
        return not configured or column in configured

    def evaluate(self, unit: WorkUnit, ctx: RuleContext) -> Iterator[Issue]:
        cell = _text_cell(unit, ctx)
        if cell is None:
            return
        text = cast(str, cell.value)
        if not p.has_zero_width(text):
            return
        yield Issue(
            rule_id=self.rule_id,
            severity=self.metadata.default_severity,
            message="This value contains an invisible character.",
            location=Location(LocationScope.CELL, cell.row, cell.column),
            suggested_fix=_suggest(self.rule_id, "Remove it", p.strip_zero_width(text)),
        )


@register.rule
class LineBreakInCellRule(BaseRule):
    """Flags embedded line breaks, which split a value across rows on export."""

    metadata = RuleMetadata(
        rule_id="encoding.line_break_in_cell",
        title="Line break inside a value",
        category=RuleScope.CELL,
        dimension=Dimension.CONSISTENCY,
        default_severity=Severity.INFO,
        description="Detects newlines inside a cell, which many target systems cannot accept.",
        param_schema={
            "replace_with": ParamSpec(type=str, default=" ", label="Replace with"),
            "columns": ParamSpec(type=tuple, default=(), label="Columns"),
        },
        has_fixer=True,
    )

    def targets_column(self, column: str, ctx: RuleContext) -> bool:
        configured = _params.columns(ctx)
        return not configured or column in configured

    def evaluate(self, unit: WorkUnit, ctx: RuleContext) -> Iterator[Issue]:
        cell = _text_cell(unit, ctx)
        if cell is None:
            return
        text = cast(str, cell.value)
        if "\n" not in text and "\r" not in text:
            return
        replacement = _params.text(ctx, "replace_with", " ")
        flattened = " ".join(text.replace("\r\n", "\n").replace("\r", "\n").split("\n"))
        if replacement != " ":
            flattened = replacement.join(text.replace("\r\n", "\n").replace("\r", "\n").split("\n"))
        yield Issue(
            rule_id=self.rule_id,
            severity=self.metadata.default_severity,
            message="This value contains a line break.",
            location=Location(LocationScope.CELL, cell.row, cell.column),
            suggested_fix=_suggest(self.rule_id, "Put it on one line", flattened),
        )


@register.rule
class UnicodeNormalizeRule(BaseRule):
    """Flags text that is not in the canonical composed form."""

    metadata = RuleMetadata(
        rule_id="encoding.unicode_normalize",
        title="Mixed unicode forms",
        category=RuleScope.CELL,
        dimension=Dimension.CONSISTENCY,
        default_severity=Severity.INFO,
        description="Detects accented text stored decomposed, which compares unequal to composed.",
        param_schema={
            "form": ParamSpec(
                type=str, default="NFC", choices=("NFC", "NFD", "NFKC"), label="Target form"
            ),
            "columns": ParamSpec(type=tuple, default=(), label="Columns"),
        },
        has_fixer=True,
    )

    def targets_column(self, column: str, ctx: RuleContext) -> bool:
        configured = _params.columns(ctx)
        return not configured or column in configured

    def evaluate(self, unit: WorkUnit, ctx: RuleContext) -> Iterator[Issue]:
        cell = _text_cell(unit, ctx)
        if cell is None:
            return
        text = cast(str, cell.value)
        form = _params.text(ctx, "form", "NFC")
        if form not in ("NFC", "NFD", "NFKC"):
            form = "NFC"
        normalized = normalize(form, text)  # type: ignore[arg-type]
        if normalized == text:
            return
        yield Issue(
            rule_id=self.rule_id,
            severity=self.metadata.default_severity,
            message=(
                "This text is stored in a different unicode form from the target, so it will "
                "not compare equal to identical-looking text."
            ),
            location=Location(LocationScope.CELL, cell.row, cell.column),
            suggested_fix=_suggest(self.rule_id, f"Normalize to {form}", normalized),
        )


@register.rule
class MojibakeRule(BaseRule):
    """Flags text decoded with the wrong codec."""

    metadata = RuleMetadata(
        rule_id="encoding.mojibake",
        title="Mis-decoded text",
        category=RuleScope.CELL,
        dimension=Dimension.VALIDITY,
        default_severity=Severity.WARNING,
        description="Detects text such as Ã© that should read é, caused by a wrong encoding.",
        param_schema={"columns": ParamSpec(type=tuple, default=(), label="Columns")},
        has_fixer=True,
    )

    def targets_column(self, column: str, ctx: RuleContext) -> bool:
        configured = _params.columns(ctx)
        return not configured or column in configured

    def evaluate(self, unit: WorkUnit, ctx: RuleContext) -> Iterator[Issue]:
        cell = _text_cell(unit, ctx)
        if cell is None:
            return
        text = cast(str, cell.value)
        if not p.looks_mojibake(text):
            return
        yield Issue(
            rule_id=self.rule_id,
            severity=self.metadata.default_severity,
            message="This text was read with the wrong encoding, so its accents are corrupted.",
            location=Location(LocationScope.CELL, cell.row, cell.column),
            suggested_fix=(
                _suggest(self.rule_id, "Re-read the accents", repaired)
                if (repaired := _undo_mojibake(text)) is not None
                else None
            ),
        )


def _undo_mojibake(text: str) -> str | None:
    """Re-decode UTF-8 bytes that were read as Latin-1, or ``None`` if that does not help."""
    try:
        repaired = text.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return None
    return repaired if repaired != text and not p.looks_mojibake(repaired) else None


@register.rule
class EmailLowercaseRule(BaseRule):
    """Flags email addresses that are not lowercase."""

    metadata = RuleMetadata(
        rule_id="casing.email_lowercase",
        title="Email address not lowercase",
        category=RuleScope.CELL,
        dimension=Dimension.CONSISTENCY,
        default_severity=Severity.INFO,
        description="Detects mixed-case addresses, which de-duplicate poorly.",
        param_schema={"columns": ParamSpec(type=tuple, default=(), label="Columns")},
        has_fixer=True,
    )

    def targets_column(self, column: str, ctx: RuleContext) -> bool:
        configured = _params.columns(ctx)
        return column in configured if configured else "email" in column.lower()

    def evaluate(self, unit: WorkUnit, ctx: RuleContext) -> Iterator[Issue]:
        cell = _text_cell(unit, ctx)
        if cell is None:
            return
        configured = _params.columns(ctx)
        if not configured and "email" not in cell.column.lower():
            return
        text = cast(str, cell.value).strip()
        if not p.is_email(text) or text == text.lower():
            return
        yield Issue(
            rule_id=self.rule_id,
            severity=self.metadata.default_severity,
            message="This address is not lowercase, so it may not match its duplicates.",
            location=Location(LocationScope.CELL, cell.row, cell.column),
            suggested_fix=_suggest(self.rule_id, "Lowercase it", text.lower()),
        )


@register.rule
class CasingNormalizeRule(BaseAccumulatingRule):
    """Reports a column whose values use inconsistent casing.

    A full-pass judgement: one value in a different case is only wrong relative to the rest of
    the column. Reported once per column, because fixing it is a column-wide decision.
    """

    metadata = RuleMetadata(
        rule_id="casing.normalize",
        title="Inconsistent casing in a column",
        category=RuleScope.COLUMN,
        dimension=Dimension.CONSISTENCY,
        default_severity=Severity.INFO,
        description="Detects columns whose values disagree only in capitalisation.",
        param_schema={
            "style": ParamSpec(
                type=str, default="lower", choices=_CASING_STYLES, label="Casing style"
            ),
            "columns": ParamSpec(type=tuple, default=(), label="Columns"),
        },
        default_enabled=False,
    )

    def applies_to(self, ctx: RuleContext) -> bool:
        return bool(_params.columns(ctx))

    def new_state(self) -> object:
        return {}

    def observe(self, chunk: DatasetChunk, state: object, ctx: RuleContext) -> None:
        variants = cast(dict[str, dict[str, set[str]]], state)
        for column in _params.columns(ctx):
            values = chunk.data.get(column)
            if values is None:
                continue
            seen = variants.setdefault(column, {})
            for value in values:
                text = p.as_text(value)
                if text is None:
                    continue
                seen.setdefault(text.casefold(), set()).add(text)

    def finalize(self, state: object, ctx: RuleContext) -> Iterator[Issue]:
        variants = cast(dict[str, dict[str, set[str]]], state)
        style = _params.text(ctx, "style", "lower")
        for column in sorted(variants):
            clashes = sorted(k for k, forms in variants[column].items() if len(forms) > 1)
            if not clashes:
                continue
            example = sorted(variants[column][clashes[0]])
            yield Issue(
                rule_id=self.rule_id,
                severity=self.metadata.default_severity,
                message=(
                    f"{len(clashes)} value(s) in this column appear in more than one "
                    f"capitalisation, such as {example[0]!r} and {example[1]!r}. "
                    f"Applying {style} casing would make them match."
                ),
                location=Location(LocationScope.COLUMN, column=column),
            )
