"""Pattern and domain-format rules (catalog §2.3).

Email, phone, URL, user regex, enum membership, numeric/date range, length, character set,
and checksum. All CELL-scoped and stateless; the parsing lives in
:mod:`importdoctor.domain.rules.predicates` so it can be tested on its own.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterator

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


def _cell(unit: WorkUnit) -> CellUnit | None:
    return unit if isinstance(unit, CellUnit) else None


@register.rule
class EmailFormatRule(BaseRule):
    """Flags values in an email column that are not usable addresses."""

    metadata = RuleMetadata(
        rule_id="validity.email_format",
        title="Malformed email address",
        category=RuleScope.CELL,
        dimension=Dimension.VALIDITY,
        default_severity=Severity.WARNING,
        description="Detects email addresses that no mail system would accept.",
        param_schema={
            "columns": ParamSpec(
                type=tuple,
                default=(),
                label="Columns",
                help="Columns to check; empty means auto-detect by column name.",
            )
        },
        has_fixer=True,
    )

    def targets_column(self, column: str, ctx: RuleContext) -> bool:
        configured = _params.columns(ctx)
        if configured:
            return column in configured
        lowered = column.lower()
        return "email" in lowered or "e-mail" in lowered

    def evaluate(self, unit: WorkUnit, ctx: RuleContext) -> Iterator[Issue]:
        cell = _cell(unit)
        if cell is None:
            return
        columns = _params.columns(ctx)
        if columns:
            if cell.column not in columns:
                return
        elif "email" not in cell.column.lower() and "e-mail" not in cell.column.lower():
            return
        text = p.as_text(cell.value)
        if text is None or p.is_email(text):
            return
        repaired = _repair_email(text)
        yield Issue(
            rule_id=self.rule_id,
            severity=self.metadata.default_severity,
            message="This is not a usable email address.",
            location=Location(LocationScope.CELL, cell.row, cell.column),
            suggested_fix=(
                FixSuggestion(
                    fixer_id=self.rule_id,
                    label="Clean up the address",
                    preview_value=repaired,
                )
                if repaired is not None
                else None
            ),
        )


def _repair_email(text: str) -> str | None:
    """A conservative repair, or ``None`` when the value is beyond safe automatic fixing."""
    # Padding around the "@" separator is a formatting slip and safe to close up.
    candidate = re.sub(r"\s*@\s*", "@", text.strip())
    if any(character.isspace() for character in candidate):
        # Whitespace anywhere else is not. "radia perlman@example.com" could be radia.perlman@,
        # r.perlman@, or two columns smeared together; deleting the space used to produce a
        # deliverable-looking address that was simply invented -- exactly what PhoneFormatRule
        # refuses to do. Leave it flagged for a human to resolve.
        return None
    candidate = re.sub(r"@{2,}", "@", candidate)
    if candidate.count("@") == 1:
        local, _, domain = candidate.partition("@")
        candidate = f"{local}@{domain.lower().strip('.')}"
    return candidate if p.is_email(candidate) and candidate != text else None


@register.rule
class PhoneFormatRule(BaseRule):
    """Flags phone numbers that are not a plausible 7-15 digit number."""

    metadata = RuleMetadata(
        rule_id="validity.phone_format",
        title="Malformed phone number",
        category=RuleScope.CELL,
        dimension=Dimension.VALIDITY,
        default_severity=Severity.WARNING,
        description="Detects phone numbers with too few or too many digits.",
        param_schema={"columns": ParamSpec(type=tuple, default=(), label="Columns")},
        # No fixer: a correct E.164 number cannot be derived without knowing the region, and
        # guessing one would silently invent a phone number.
        has_fixer=False,
    )

    def targets_column(self, column: str, ctx: RuleContext) -> bool:
        configured = _params.columns(ctx)
        if configured:
            return column in configured
        return any(hint in column.lower() for hint in ("phone", "tel", "mobile", "fax"))

    def evaluate(self, unit: WorkUnit, ctx: RuleContext) -> Iterator[Issue]:
        cell = _cell(unit)
        if cell is None:
            return
        columns = _params.columns(ctx)
        if columns:
            if cell.column not in columns:
                return
        elif not any(hint in cell.column.lower() for hint in ("phone", "tel", "mobile", "fax")):
            return
        text = p.as_text(cell.value)
        if text is None or p.is_phone(text):
            return
        yield Issue(
            rule_id=self.rule_id,
            severity=self.metadata.default_severity,
            message="This does not look like a complete phone number.",
            location=Location(LocationScope.CELL, cell.row, cell.column),
        )


@register.rule
class UrlFormatRule(BaseRule):
    """Flags URLs that are missing a scheme or otherwise unusable."""

    metadata = RuleMetadata(
        rule_id="validity.url_format",
        title="Malformed URL",
        category=RuleScope.CELL,
        dimension=Dimension.VALIDITY,
        default_severity=Severity.INFO,
        description="Detects URLs that are missing a scheme or malformed.",
        param_schema={"columns": ParamSpec(type=tuple, default=(), label="Columns")},
        has_fixer=True,
    )

    def targets_column(self, column: str, ctx: RuleContext) -> bool:
        configured = _params.columns(ctx)
        if configured:
            return column in configured
        return any(hint in column.lower() for hint in ("url", "website", "link", "site"))

    def evaluate(self, unit: WorkUnit, ctx: RuleContext) -> Iterator[Issue]:
        cell = _cell(unit)
        if cell is None:
            return
        columns = _params.columns(ctx)
        if columns:
            if cell.column not in columns:
                return
        elif not any(hint in cell.column.lower() for hint in ("url", "website", "link", "site")):
            return
        text = p.as_text(cell.value)
        if text is None or p.is_url(text):
            return
        candidate = f"https://{text.strip()}"
        yield Issue(
            rule_id=self.rule_id,
            severity=self.metadata.default_severity,
            message="This web address has no scheme (http:// or https://).",
            location=Location(LocationScope.CELL, cell.row, cell.column),
            suggested_fix=(
                FixSuggestion(fixer_id=self.rule_id, label="Add https://", preview_value=candidate)
                if p.is_url(candidate)
                else None
            ),
        )


@register.rule
class RegexConstraintRule(BaseRule):
    """Flags values failing a user-supplied regular expression."""

    metadata = RuleMetadata(
        rule_id="validity.regex_constraint",
        title="Value fails required pattern",
        category=RuleScope.CELL,
        dimension=Dimension.VALIDITY,
        default_severity=Severity.ERROR,
        description="Checks values against a pattern you supply.",
        param_schema={
            "pattern": ParamSpec(type=str, default="", label="Pattern"),
            "columns": ParamSpec(type=tuple, default=(), label="Columns"),
        },
        default_enabled=False,
    )

    def applies_to(self, ctx: RuleContext) -> bool:
        return bool(ctx.params.get("pattern"))

    def targets_column(self, column: str, ctx: RuleContext) -> bool:
        configured = _params.columns(ctx)
        return not configured or column in configured

    def evaluate(self, unit: WorkUnit, ctx: RuleContext) -> Iterator[Issue]:
        cell = _cell(unit)
        if cell is None or not _params.in_scope(cell, ctx):
            return
        pattern = str(ctx.params.get("pattern", ""))
        try:
            compiled = re.compile(pattern)
        except re.error:
            return  # an unusable pattern is a configuration problem, not a data problem
        text = p.as_text(cell.value)
        if text is None or compiled.search(text):
            return
        yield Issue(
            rule_id=self.rule_id,
            severity=self.metadata.default_severity,
            message="This value does not match the required pattern.",
            location=Location(LocationScope.CELL, cell.row, cell.column),
        )


@register.rule
class EnumAllowedValuesRule(BaseRule):
    """Flags values outside a configured allowed set."""

    metadata = RuleMetadata(
        rule_id="validity.enum_allowed_values",
        title="Value not in the allowed list",
        category=RuleScope.CELL,
        dimension=Dimension.VALIDITY,
        default_severity=Severity.ERROR,
        description="Checks values against a fixed list of accepted entries.",
        param_schema={
            "values": ParamSpec(type=tuple, default=(), label="Allowed values"),
            "case_insensitive": ParamSpec(type=bool, default=True, label="Ignore case"),
            "columns": ParamSpec(type=tuple, default=(), label="Columns"),
        },
        has_fixer=True,
        default_enabled=False,
    )

    def applies_to(self, ctx: RuleContext) -> bool:
        return bool(_params.columns(ctx, "values"))

    def targets_column(self, column: str, ctx: RuleContext) -> bool:
        configured = _params.columns(ctx)
        return not configured or column in configured

    def evaluate(self, unit: WorkUnit, ctx: RuleContext) -> Iterator[Issue]:
        cell = _cell(unit)
        if cell is None or not _params.in_scope(cell, ctx):
            return
        allowed = _params.columns(ctx, "values")
        text = p.as_text(cell.value)
        if text is None:
            return
        fold = bool(ctx.params.get("case_insensitive", True))
        haystack = {v.casefold() for v in allowed} if fold else set(allowed)
        needle = text.casefold() if fold else text
        if needle in haystack:
            return
        snapped = next((v for v in allowed if v.casefold() == text.casefold()), None)
        yield Issue(
            rule_id=self.rule_id,
            severity=self.metadata.default_severity,
            message="This value is not one of the accepted entries.",
            location=Location(LocationScope.CELL, cell.row, cell.column),
            suggested_fix=(
                FixSuggestion(
                    fixer_id=self.rule_id, label="Use the accepted spelling", preview_value=snapped
                )
                if snapped is not None
                else None
            ),
        )


@register.rule
class RangeMinMaxRule(BaseRule):
    """Flags numbers outside a configured range."""

    metadata = RuleMetadata(
        rule_id="validity.range_min_max",
        title="Number out of range",
        category=RuleScope.CELL,
        dimension=Dimension.VALIDITY,
        default_severity=Severity.ERROR,
        description="Checks that numbers fall between a minimum and maximum.",
        param_schema={
            "min": ParamSpec(type=float, default=None, label="Minimum"),
            "max": ParamSpec(type=float, default=None, label="Maximum"),
            "columns": ParamSpec(type=tuple, default=(), label="Columns"),
        },
        default_enabled=False,
    )

    def applies_to(self, ctx: RuleContext) -> bool:
        return ctx.params.get("min") is not None or ctx.params.get("max") is not None

    def targets_column(self, column: str, ctx: RuleContext) -> bool:
        configured = _params.columns(ctx)
        return not configured or column in configured

    def evaluate(self, unit: WorkUnit, ctx: RuleContext) -> Iterator[Issue]:
        cell = _cell(unit)
        if cell is None or not _params.in_scope(cell, ctx):
            return
        text = p.as_text(cell.value)
        if text is None:
            return
        number = p.parse_number(text)
        if number is None:
            return
        low, high = ctx.params.get("min"), ctx.params.get("max")
        if isinstance(low, (int, float)) and number < low:
            yield self._issue(cell, f"below the minimum of {low}")
        elif isinstance(high, (int, float)) and number > high:
            yield self._issue(cell, f"above the maximum of {high}")

    def _issue(self, cell: CellUnit, why: str) -> Issue:
        return Issue(
            rule_id=self.rule_id,
            severity=self.metadata.default_severity,
            message=f"This number is {why}.",
            location=Location(LocationScope.CELL, cell.row, cell.column),
        )


@register.rule
class LengthConstraintRule(BaseRule):
    """Flags text shorter or longer than the configured bounds."""

    metadata = RuleMetadata(
        rule_id="validity.length_constraint",
        title="Text length out of bounds",
        category=RuleScope.CELL,
        dimension=Dimension.VALIDITY,
        default_severity=Severity.WARNING,
        description="Checks that text fits a minimum and maximum length.",
        param_schema={
            "min_len": ParamSpec(type=int, default=None, label="Minimum length"),
            "max_len": ParamSpec(type=int, default=None, label="Maximum length"),
            "columns": ParamSpec(type=tuple, default=(), label="Columns"),
        },
        has_fixer=True,
        default_enabled=False,
    )

    def applies_to(self, ctx: RuleContext) -> bool:
        return ctx.params.get("min_len") is not None or ctx.params.get("max_len") is not None

    def targets_column(self, column: str, ctx: RuleContext) -> bool:
        configured = _params.columns(ctx)
        return not configured or column in configured

    def evaluate(self, unit: WorkUnit, ctx: RuleContext) -> Iterator[Issue]:
        cell = _cell(unit)
        if cell is None or not _params.in_scope(cell, ctx):
            return
        text = p.as_text(cell.value)
        if text is None:
            return
        low, high = ctx.params.get("min_len"), ctx.params.get("max_len")
        if isinstance(low, int) and len(text) < low:
            yield Issue(
                rule_id=self.rule_id,
                severity=self.metadata.default_severity,
                message=f"This is shorter than the required {low} characters.",
                location=Location(LocationScope.CELL, cell.row, cell.column),
            )
        elif isinstance(high, int) and len(text) > high:
            yield Issue(
                rule_id=self.rule_id,
                severity=self.metadata.default_severity,
                message=f"This is longer than the allowed {high} characters.",
                location=Location(LocationScope.CELL, cell.row, cell.column),
                suggested_fix=FixSuggestion(
                    fixer_id=self.rule_id,
                    label=f"Shorten to {high} characters",
                    preview_value=text[:high],
                ),
            )


@register.rule
class CharsetConstraintRule(BaseRule):
    """Flags characters outside an allowed set (e.g. an ASCII-only field)."""

    metadata = RuleMetadata(
        rule_id="validity.charset_constraint",
        title="Disallowed characters",
        category=RuleScope.CELL,
        dimension=Dimension.VALIDITY,
        default_severity=Severity.WARNING,
        description="Checks that text uses only the characters a target system accepts.",
        param_schema={
            "allowed": ParamSpec(
                type=str, default="ascii", choices=("ascii", "latin1"), label="Character set"
            ),
            "columns": ParamSpec(type=tuple, default=(), label="Columns"),
        },
        has_fixer=True,
        default_enabled=False,
    )

    def targets_column(self, column: str, ctx: RuleContext) -> bool:
        configured = _params.columns(ctx)
        return not configured or column in configured

    def evaluate(self, unit: WorkUnit, ctx: RuleContext) -> Iterator[Issue]:
        cell = _cell(unit)
        if cell is None or not _params.in_scope(cell, ctx):
            return
        text = p.as_text(cell.value)
        if text is None:
            return
        encoding = str(ctx.params.get("allowed", "ascii"))
        try:
            text.encode(encoding)
        except (UnicodeEncodeError, LookupError):
            transliterated = _transliterate(text, encoding)
            yield Issue(
                rule_id=self.rule_id,
                severity=self.metadata.default_severity,
                message=f"This contains characters outside the {encoding} set.",
                location=Location(LocationScope.CELL, cell.row, cell.column),
                suggested_fix=(
                    FixSuggestion(
                        fixer_id=self.rule_id,
                        label=f"Rewrite using {encoding} characters",
                        preview_value=transliterated,
                    )
                    if transliterated is not None
                    else None
                ),
            )


@register.rule
class ChecksumRule(BaseRule):
    """Flags identifiers that fail their checksum (Luhn: cards, some national IDs)."""

    metadata = RuleMetadata(
        rule_id="validity.checksum",
        title="Failing checksum",
        category=RuleScope.CELL,
        dimension=Dimension.VALIDITY,
        default_severity=Severity.ERROR,
        description="Verifies check digits so a mistyped identifier is caught.",
        param_schema={
            "scheme": ParamSpec(type=str, default="luhn", choices=("luhn",), label="Scheme"),
            "columns": ParamSpec(type=tuple, default=(), label="Columns"),
        },
        default_enabled=False,
    )

    def applies_to(self, ctx: RuleContext) -> bool:
        return bool(_params.columns(ctx))

    def targets_column(self, column: str, ctx: RuleContext) -> bool:
        configured = _params.columns(ctx)
        return not configured or column in configured

    def evaluate(self, unit: WorkUnit, ctx: RuleContext) -> Iterator[Issue]:
        cell = _cell(unit)
        if cell is None or not _params.in_scope(cell, ctx):
            return
        text = p.as_text(cell.value)
        if text is None or p.luhn_valid(text):
            return
        yield Issue(
            rule_id=self.rule_id,
            severity=self.metadata.default_severity,
            message="This identifier fails its check digit, so it was probably mistyped.",
            location=Location(LocationScope.CELL, cell.row, cell.column),
        )


def _transliterate(text: str, encoding: str) -> str | None:
    """The nearest representable form, or ``None`` when nothing survives.

    Decomposing first turns "é" into "e" plus a combining accent, so dropping the unencodable
    combining marks leaves readable text rather than a hole.
    """
    try:
        candidate = unicodedata.normalize("NFKD", text).encode(encoding, "ignore").decode(encoding)
    except LookupError:
        return None  # an unknown codec is a configuration error; report it without a fix
    candidate = candidate.strip()
    return candidate if candidate and candidate != text else None
