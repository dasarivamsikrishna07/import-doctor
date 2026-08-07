"""Number, currency, and boolean formatting rules (catalog §2.1).

The recurring problem is that a number arrives dressed as text — ``$1,200.00``, ``1.234,56``,
``(500)``, ``1.23E+11`` — and every downstream system rejects it. These rules detect the
dressing and propose the bare number, without ever touching values that are genuinely text.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import cast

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

_CURRENCY_SYMBOLS = "$€£¥₹₽"
_GROUPED = re.compile(r"^[+-]?\d{1,3}([,. ]\d{3})+([.,]\d+)?$")
#: Compiled once: these run per cell, so a module-level re call would pay a cache
#: lookup on every value in the file.
#: ISO 4217 alphabetic codes. Matching *any* three capitals followed by a digit read reference
#: numbers as money: a government spend file offered to rewrite transaction number GDS0012345 as
#: 12345, destroying the prefix and the leading zeros of the column that identifies each row.
#: NHS0001, ORD1234 and ABC123 matched too.
_ISO_4217: frozenset[str] = frozenset(
    """
    AED AFN ALL AMD ANG AOA ARS AUD AWG AZN BAM BBD BDT BGN BHD BIF BMD BND BOB BRL BSD BTN BWP
    BYN BZD CAD CDF CHF CLP CNY COP CRC CUP CVE CZK DJF DKK DOP DZD EGP ERN ETB EUR FJD FKP GBP
    GEL GHS GIP GMD GNF GTQ GYD HKD HNL HRK HTG HUF IDR ILS INR IQD IRR ISK JMD JOD JPY KES KGS
    KHR KMF KPW KRW KWD KYD KZT LAK LBP LKR LRD LSL LYD MAD MDL MGA MKD MMK MNT MOP MRU MUR MVR
    MWK MXN MYR MZN NAD NGN NIO NOK NPR NZD OMR PAB PEN PGK PHP PKR PLN PYG QAR RON RSD RUB RWF
    SAR SBD SCR SDG SEK SGD SHP SLE SOS SRD SSP STN SVC SYP SZL THB TJS TMT TND TOP TRY TTD TWD
    TZS UAH UGX USD UYU UZS VES VND VUV WST XAF XCD XOF XPF YER ZAR ZMW ZWL
    """.split()
)
#: A three-letter code, optional space, then the amount. The code must be a real currency and
#: the amount must not look like an identifier (see ``_is_currency_coded``).
_CURRENCY_CODE = re.compile(r"^([A-Z]{3})\s*([\d(].*)$")


def _is_currency_coded(text: str) -> bool:
    """Whether ``text`` is an amount written with an ISO 4217 code, e.g. ``EUR 50``.

    A leading zero in the amount means an identifier rather than money -- nobody writes fifty
    euros as ``EUR 0050`` -- so those are left alone even when the prefix is a genuine code.
    """
    match = _CURRENCY_CODE.match(text)
    if match is None or match.group(1) not in _ISO_4217:
        return False
    amount = match.group(2).lstrip("(")
    return not (len(amount) > 1 and amount[0] == "0" and amount[1].isdigit())


_SCIENTIFIC_WHOLE = re.compile(r"[+-]?\d+(\.\d+)?[eE][+-]?\d+")
_TRUE_TOKENS = ("y", "yes", "true", "t", "1")
_FALSE_TOKENS = ("n", "no", "false", "f", "0")


#: Beyond this, float comparison stops being trustworthy and the source formatting is not
#: worth reproducing anyway.
_MAX_TRACKED_DECIMALS = 6


def _plain(number: float) -> str:
    """The number without grouping or exponent, keeping integers integral."""
    if number == int(number) and abs(number) < 1e16:
        return str(int(number))
    return f"{number:f}".rstrip("0").rstrip(".")


def _plain_like(number: float, source: str) -> str:
    """``_plain``, but keeping however many decimal places the source value showed.

    Dropping them made a cleaned column less consistent than the dirty one it came from: an
    accounting export turned "1,000.00" into "1000" while the "200.00" beside it -- which had no
    separator and so was never touched -- kept its pence. A currency column must not come out of
    a cleaning tool with mixed precision.
    """
    decimals = _decimals_shown(source, number)
    return _plain(number) if decimals == 0 else f"{number:.{decimals}f}"


def _decimals_shown(source: str, number: float) -> int:
    """How many decimal places ``source`` wrote, inferred from its digits and parsed value.

    Reading the separators directly is ambiguous -- "3,200,000" and "1.234,56" disagree about
    what a comma means. Comparing every digit in the text against the parsed value settles it
    without having to guess a locale.
    """
    digits = "".join(character for character in source if character.isdigit())
    if not digits:
        return 0
    target = int(digits)
    magnitude = abs(number)
    for decimals in range(_MAX_TRACKED_DECIMALS + 1):
        if abs(magnitude * (10**decimals) - target) < 0.5:
            return decimals
    return 0


#: Per-column tallies accumulated during the finalize phase.
_ZeroState = dict[str, dict[str, int]]


@register.rule
class CurrencyCleanupRule(BaseRule):
    """Flags numbers carrying a currency symbol or code."""

    metadata = RuleMetadata(
        rule_id="validity.currency_cleanup",
        title="Currency symbol inside a number",
        category=RuleScope.CELL,
        dimension=Dimension.VALIDITY,
        default_severity=Severity.WARNING,
        description="Detects amounts stored with a currency symbol or code.",
        param_schema={"columns": ParamSpec(type=tuple, default=(), label="Columns")},
        has_fixer=True,
    )

    def targets_column(self, column: str, ctx: RuleContext) -> bool:
        configured = _params.columns(ctx)
        return not configured or column in configured

    def evaluate(self, unit: WorkUnit, ctx: RuleContext) -> Iterator[Issue]:
        if not isinstance(unit, CellUnit) or not _params.in_scope(unit, ctx):
            return
        text = p.as_text(unit.value)
        if text is None:
            return
        has_symbol = any(symbol in text for symbol in _CURRENCY_SYMBOLS)
        has_code = _is_currency_coded(text)
        if not (has_symbol or has_code):
            return
        number = p.parse_number(text)
        if number is None:
            return
        if _plain_like(number, text) == text:
            # The "fix" would write back what is already there. 7.925 matched the grouped-number
            # pattern -- a dot before three digits reads as a thousands separator -- so a clean
            # column of decimal fares raised 109 issues no one could act on. An issue whose
            # repair changes nothing is noise, and noise is what stops people reading the list.
            return
        yield Issue(
            rule_id=self.rule_id,
            severity=self.metadata.default_severity,
            message="This amount carries a currency symbol, so it will not import as a number.",
            location=Location(LocationScope.CELL, unit.row, unit.column),
            suggested_fix=FixSuggestion(
                fixer_id=self.rule_id,
                label="Keep the number only",
                preview_value=_plain_like(number, text),
            ),
        )


@register.rule
class NumberCleanupRule(BaseRule):
    """Flags numbers polluted by thousands separators or spaces."""

    metadata = RuleMetadata(
        rule_id="validity.number_cleanup",
        title="Number with grouping separators",
        category=RuleScope.CELL,
        dimension=Dimension.VALIDITY,
        default_severity=Severity.WARNING,
        description="Detects numbers written with thousands separators or spaces.",
        param_schema={"columns": ParamSpec(type=tuple, default=(), label="Columns")},
        has_fixer=True,
    )

    def targets_column(self, column: str, ctx: RuleContext) -> bool:
        configured = _params.columns(ctx)
        return not configured or column in configured

    def evaluate(self, unit: WorkUnit, ctx: RuleContext) -> Iterator[Issue]:
        if not isinstance(unit, CellUnit) or not _params.in_scope(unit, ctx):
            return
        text = p.as_text(unit.value)
        if text is None or any(symbol in text for symbol in _CURRENCY_SYMBOLS):
            return  # currency_cleanup owns symbol-bearing values
        if not _GROUPED.match(text):
            return
        number = p.parse_number(text)
        if number is None:
            return
        if _plain_like(number, text) == text:
            # The "fix" would write back what is already there. 7.925 matched the grouped-number
            # pattern -- a dot before three digits reads as a thousands separator -- so a clean
            # column of decimal fares raised 109 issues no one could act on. An issue whose
            # repair changes nothing is noise, and noise is what stops people reading the list.
            return
        yield Issue(
            rule_id=self.rule_id,
            severity=self.metadata.default_severity,
            message="This number contains grouping separators that will not import.",
            location=Location(LocationScope.CELL, unit.row, unit.column),
            suggested_fix=FixSuggestion(
                fixer_id=self.rule_id,
                label="Remove the separators",
                preview_value=_plain_like(number, text),
            ),
        )


@register.rule
class ScientificNotationRule(BaseRule):
    """Flags identifiers that a spreadsheet has rendered in scientific notation."""

    metadata = RuleMetadata(
        rule_id="validity.scientific_notation",
        title="Value shown in scientific notation",
        category=RuleScope.CELL,
        dimension=Dimension.VALIDITY,
        default_severity=Severity.WARNING,
        description="Detects long numbers or IDs collapsed to a form like 1.23E+11.",
        param_schema={"columns": ParamSpec(type=tuple, default=(), label="Columns")},
        has_fixer=True,
    )

    def targets_column(self, column: str, ctx: RuleContext) -> bool:
        configured = _params.columns(ctx)
        return not configured or column in configured

    def evaluate(self, unit: WorkUnit, ctx: RuleContext) -> Iterator[Issue]:
        if not isinstance(unit, CellUnit) or not _params.in_scope(unit, ctx):
            return
        text = p.as_text(unit.value)
        if text is None or not _SCIENTIFIC_WHOLE.fullmatch(text):
            return
        number = p.parse_number(text)
        if number is None:
            return
        if _plain_like(number, text) == text:
            # The "fix" would write back what is already there. 7.925 matched the grouped-number
            # pattern -- a dot before three digits reads as a thousands separator -- so a clean
            # column of decimal fares raised 109 issues no one could act on. An issue whose
            # repair changes nothing is noise, and noise is what stops people reading the list.
            return
        yield Issue(
            rule_id=self.rule_id,
            severity=self.metadata.default_severity,
            message="A spreadsheet has shortened this value; digits may already be lost.",
            location=Location(LocationScope.CELL, unit.row, unit.column),
            suggested_fix=FixSuggestion(
                fixer_id=self.rule_id, label="Write it out in full", preview_value=_plain(number)
            ),
        )


@register.rule
class PrecisionOverflowRule(BaseRule):
    """Flags values with more decimal places than the target allows."""

    metadata = RuleMetadata(
        rule_id="validity.precision_overflow",
        title="Too many decimal places",
        category=RuleScope.CELL,
        dimension=Dimension.VALIDITY,
        default_severity=Severity.INFO,
        description="Detects numbers carrying more decimals than the target accepts.",
        param_schema={
            "max_decimals": ParamSpec(type=int, default=None, label="Maximum decimals"),
            "columns": ParamSpec(type=tuple, default=(), label="Columns"),
        },
        has_fixer=True,
        default_enabled=False,
    )

    def applies_to(self, ctx: RuleContext) -> bool:
        return ctx.params.get("max_decimals") is not None

    def targets_column(self, column: str, ctx: RuleContext) -> bool:
        configured = _params.columns(ctx)
        return not configured or column in configured

    def evaluate(self, unit: WorkUnit, ctx: RuleContext) -> Iterator[Issue]:
        if not isinstance(unit, CellUnit) or not _params.in_scope(unit, ctx):
            return
        text = p.as_text(unit.value)
        if text is None or "." not in text:
            return
        number = p.parse_number(text)
        if number is None:
            return
        limit = _params.integer(ctx, "max_decimals", 2)
        decimals = len(text.rsplit(".", 1)[-1])
        if decimals <= limit:
            return
        yield Issue(
            rule_id=self.rule_id,
            severity=self.metadata.default_severity,
            message=f"This number has {decimals} decimal places; the target allows {limit}.",
            location=Location(LocationScope.CELL, unit.row, unit.column),
            suggested_fix=FixSuggestion(
                fixer_id=self.rule_id,
                label=f"Round to {limit} decimals",
                preview_value=f"{number:.{limit}f}",
            ),
        )


@register.rule
class BooleanFormatRule(BaseRule):
    """Flags inconsistent boolean spellings within a column."""

    metadata = RuleMetadata(
        rule_id="validity.boolean_format",
        title="Inconsistent yes/no values",
        category=RuleScope.CELL,
        dimension=Dimension.CONSISTENCY,
        default_severity=Severity.INFO,
        description="Normalizes Y/N, 1/0, and true/false to one spelling.",
        param_schema={
            "target": ParamSpec(
                type=str,
                default="true/false",
                choices=("true/false", "yes/no", "1/0"),
                label="Target spelling",
            ),
            "columns": ParamSpec(type=tuple, default=(), label="Columns"),
        },
        has_fixer=True,
        default_enabled=False,
    )

    def applies_to(self, ctx: RuleContext) -> bool:
        return bool(_params.columns(ctx))

    def targets_column(self, column: str, ctx: RuleContext) -> bool:
        return column in _params.columns(ctx)

    def evaluate(self, unit: WorkUnit, ctx: RuleContext) -> Iterator[Issue]:
        if not isinstance(unit, CellUnit) or unit.column not in _params.columns(ctx):
            return
        text = p.as_text(unit.value)
        if text is None:
            return
        lowered = text.casefold()
        if lowered in _TRUE_TOKENS:
            canonical = _canonical_boolean(ctx, truthy=True)
        elif lowered in _FALSE_TOKENS:
            canonical = _canonical_boolean(ctx, truthy=False)
        else:
            return
        if text == canonical:
            return
        yield Issue(
            rule_id=self.rule_id,
            severity=self.metadata.default_severity,
            message="This yes/no value is written differently from the target spelling.",
            location=Location(LocationScope.CELL, unit.row, unit.column),
            suggested_fix=FixSuggestion(
                fixer_id=self.rule_id, label=f"Use {canonical}", preview_value=canonical
            ),
        )


def _canonical_boolean(ctx: RuleContext, *, truthy: bool) -> str:
    target = _params.text(ctx, "target", "true/false")
    true_word, _, false_word = target.partition("/")
    return true_word if truthy else false_word


@register.rule
class LeadingZeroLossRule(BaseAccumulatingRule):
    """Reports an identifier column that numeric typing has already damaged.

    Needs the whole column: a single ``1234`` proves nothing, but a column of fixed-width
    codes where some rows kept their zero and others did not is unmistakable evidence that a
    tool stripped them. Reported as a column issue because the fix is to re-type the column.
    """

    metadata = RuleMetadata(
        rule_id="validity.leading_zero_loss",
        title="Leading zeros lost from an identifier column",
        category=RuleScope.COLUMN,
        dimension=Dimension.ACCURACY,
        default_severity=Severity.WARNING,
        description="Detects ID columns where numeric conversion has stripped leading zeros.",
        param_schema={"columns": ParamSpec(type=tuple, default=(), label="Columns")},
    )

    def new_state(self) -> object:
        return {}

    def observe(self, chunk: DatasetChunk, state: object, ctx: RuleContext) -> None:
        counts_by_column = cast(_ZeroState, state)
        configured = _params.columns(ctx)
        for column, values in chunk.data.items():
            if configured and column not in configured:
                continue
            counts = counts_by_column.setdefault(column, {"padded": 0, "bare": 0, "width": 0})
            for value in values:
                text = p.as_text(value)
                if text is None or not text.isdigit():
                    continue
                if text.startswith("0"):
                    counts["padded"] += 1
                    counts["width"] = max(counts["width"], len(text))
                else:
                    counts["bare"] += 1

    def finalize(self, state: object, ctx: RuleContext) -> Iterator[Issue]:
        counts_by_column = cast(_ZeroState, state)
        for column in sorted(counts_by_column):
            counts = counts_by_column[column]
            # Both forms present means the column is a fixed-width code that lost its padding
            # somewhere; all-padded or all-bare is simply a consistent column.
            if counts["padded"] == 0 or counts["bare"] == 0:
                continue
            yield Issue(
                rule_id=self.rule_id,
                severity=self.metadata.default_severity,
                message=(
                    f"Some values in this column are padded to {counts['width']} digits and "
                    "others are not, so leading zeros have probably been lost."
                ),
                location=Location(LocationScope.COLUMN, column=column),
            )
