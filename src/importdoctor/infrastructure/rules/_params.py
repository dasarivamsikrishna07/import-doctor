"""Typed access to rule parameters.

``RuleContext.params`` is an untyped mapping because it carries user configuration loaded
from disk, so every rule would otherwise repeat the same coercion. These helpers give a rule
a value of the type it expects, or the fallback — a bad configured value must never take down
a validation run over the user's data.
"""

from __future__ import annotations

from collections.abc import Sequence

from importdoctor.domain.rules.base import CellUnit, RuleContext


def columns(ctx: RuleContext, key: str = "columns") -> tuple[str, ...]:
    """The column names a rule is scoped to; empty means "no restriction".

    Accepts a single name as well as a collection, because one column is what a user types.
    """
    raw = ctx.params.get(key)
    # Fast path: unconfigured is by far the common case, and this runs once per cell per rule —
    # tens of millions of times on a large file — so it must not build anything.
    if raw is None or raw == ():
        return ()
    if isinstance(raw, str):
        return (raw,)
    if isinstance(raw, tuple) and all(isinstance(item, str) for item in raw):
        return raw
    if isinstance(raw, Sequence):
        return tuple(str(item) for item in raw)
    return ()


def in_scope(cell: CellUnit, ctx: RuleContext, key: str = "columns") -> bool:
    configured = columns(ctx, key)
    return not configured or cell.column in configured


def integer(ctx: RuleContext, key: str, fallback: int) -> int:
    value = ctx.params.get(key)
    if isinstance(value, bool) or value is None:
        return fallback
    if isinstance(value, (int, float)):
        return int(value)
    if isinstance(value, str):
        try:
            return int(float(value))
        except ValueError:
            return fallback
    return fallback


def number(ctx: RuleContext, key: str) -> float | None:
    """A configured number, or ``None`` when unset or unusable."""
    value = ctx.params.get(key)
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            return None
    return None


def text(ctx: RuleContext, key: str, fallback: str) -> str:
    value = ctx.params.get(key)
    return fallback if value is None else str(value)


def flag(ctx: RuleContext, key: str, fallback: bool) -> bool:
    value = ctx.params.get(key)
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes"}
    return fallback
