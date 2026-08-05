"""Every rule's column-targeting declaration.

``targets_column`` is what makes a wide file affordable: the engine asks once per column and
skips every cell of a column the rule declines. A rule that answers wrongly either does no work
(silently missing issues) or all the work (slowly), so each declaration is checked directly.
"""

from __future__ import annotations

import pytest

from importdoctor.domain.rules.base import RuleContext, RuleScope
from importdoctor.infrastructure.registry import build_default_registry
from tests.fakes.fake_dataset import FakeDataset

_DATASET = FakeDataset(["a"], [["x"]])


def _ctx(**params: object) -> RuleContext:
    return RuleContext(dataset=_DATASET, params=params)


def _streaming_rules() -> list[object]:
    return [
        rule
        for rule in build_default_registry().all_rules()
        if rule.metadata.category in (RuleScope.CELL, RuleScope.ROW)
    ]


@pytest.mark.parametrize("rule", _streaming_rules(), ids=lambda r: r.rule_id)
def test_explicit_columns_restrict_targeting(rule: object) -> None:
    """A rule given explicit columns must decline everything else.

    Rules that take no column parameter are exempt: they are row-scoped or apply everywhere.
    """
    schema = rule.metadata.param_schema  # type: ignore[attr-defined]
    if "columns" not in schema:
        return
    ctx = _ctx(columns=("chosen",))
    assert rule.targets_column("chosen", ctx) is True  # type: ignore[attr-defined]
    assert rule.targets_column("other", ctx) is False  # type: ignore[attr-defined]


@pytest.mark.parametrize("rule", _streaming_rules(), ids=lambda r: r.rule_id)
def test_targeting_is_decided_without_configuration(rule: object) -> None:
    """Unconfigured targeting must be answerable and must not raise."""
    assert isinstance(rule.targets_column("anything", _ctx()), bool)  # type: ignore[attr-defined]


@pytest.mark.parametrize(
    ("rule_id", "column", "expected"),
    [
        ("validity.email_format", "email", True),
        ("validity.email_format", "work_email", True),
        ("validity.email_format", "city", False),
        ("casing.email_lowercase", "email", True),
        ("casing.email_lowercase", "city", False),
        ("validity.phone_format", "mobile", True),
        ("validity.phone_format", "city", False),
        ("validity.url_format", "website", True),
        ("validity.url_format", "city", False),
        ("validity.date_invalid", "created_at", True),
        ("validity.date_invalid", "dob", True),
        ("validity.date_invalid", "amount", False),
        ("validity.date_format", "signup_date", True),
        ("validity.date_format", "amount", False),
    ],
)
def test_name_hinted_rules_pick_their_columns(rule_id: str, column: str, expected: bool) -> None:
    """Rules useful out of the box target by column name; the hints are part of the contract."""
    rule = build_default_registry().get(rule_id)
    assert rule.targets_column(column, _ctx()) is expected  # type: ignore[attr-defined]


@pytest.mark.parametrize(
    "rule_id",
    ["validity.time_format", "validity.boolean_format"],
)
def test_opt_in_rules_target_nothing_until_configured(rule_id: str) -> None:
    """A rule with no safe default must stay off rather than guess a column."""
    rule = build_default_registry().get(rule_id)
    assert rule.targets_column("anything", _ctx()) is False  # type: ignore[attr-defined]
    assert rule.targets_column("x", _ctx(columns=("x",))) is True  # type: ignore[attr-defined]
