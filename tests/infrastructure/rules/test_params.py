"""Tests for typed rule-parameter access.

Parameters come from user configuration on disk, so every helper has to survive a value of
the wrong type: a bad setting must degrade to the fallback, never abort a validation run.
"""

from __future__ import annotations

from importdoctor.domain.rules.base import CellUnit, RuleContext
from importdoctor.infrastructure.rules import _params
from tests.fakes.fake_dataset import FakeDataset


def _ctx(**params: object) -> RuleContext:
    return RuleContext(dataset=FakeDataset(["a"], [["x"]]), params=params)


def test_columns_accepts_a_single_name_or_a_collection() -> None:
    assert _params.columns(_ctx(columns="email")) == ("email",)
    assert _params.columns(_ctx(columns=["a", "b"])) == ("a", "b")
    assert _params.columns(_ctx()) == ()


def test_columns_ignores_a_value_of_the_wrong_shape() -> None:
    assert _params.columns(_ctx(columns=123)) == ()


def test_columns_reads_an_alternate_key() -> None:
    assert _params.columns(_ctx(values=("x",)), "values") == ("x",)


def test_in_scope_is_open_when_unconfigured() -> None:
    cell = CellUnit(0, "email", "x")
    assert _params.in_scope(cell, _ctx()) is True
    assert _params.in_scope(cell, _ctx(columns=("email",))) is True
    assert _params.in_scope(cell, _ctx(columns=("other",))) is False


def test_integer_coerces_and_falls_back() -> None:
    assert _params.integer(_ctx(n=5), "n", 0) == 5
    assert _params.integer(_ctx(n="7"), "n", 0) == 7
    assert _params.integer(_ctx(n=2.9), "n", 0) == 2
    assert _params.integer(_ctx(n="nope"), "n", 3) == 3
    assert _params.integer(_ctx(), "n", 3) == 3
    assert _params.integer(_ctx(n=True), "n", 3) == 3  # a flag is not a count
    assert _params.integer(_ctx(n=["x"]), "n", 3) == 3


def test_number_returns_none_when_unset_or_unusable() -> None:
    assert _params.number(_ctx(v=1.5), "v") == 1.5
    assert _params.number(_ctx(v="2.5"), "v") == 2.5
    assert _params.number(_ctx(v=3), "v") == 3.0
    assert _params.number(_ctx(), "v") is None
    assert _params.number(_ctx(v="nope"), "v") is None
    assert _params.number(_ctx(v=True), "v") is None
    assert _params.number(_ctx(v=object()), "v") is None


def test_text_and_flag() -> None:
    assert _params.text(_ctx(t="x"), "t", "d") == "x"
    assert _params.text(_ctx(), "t", "d") == "d"
    assert _params.text(_ctx(t=5), "t", "d") == "5"
    assert _params.flag(_ctx(b=True), "b", False) is True
    assert _params.flag(_ctx(b="yes"), "b", False) is True
    assert _params.flag(_ctx(b="no"), "b", True) is False
    assert _params.flag(_ctx(), "b", True) is True
    assert _params.flag(_ctx(b=object()), "b", True) is True
