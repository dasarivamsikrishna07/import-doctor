"""The ``param(...)`` helper: author-friendly configurable parameters (plugin SDK §6).

A :class:`Param` is a small descriptor a rule/exporter declares as a class attribute; at runtime
``self.<param>.get(ctx)`` reads and validates the value from ``ctx.params``. Pure stdlib and
deterministic. The authoritative parameter declaration is this code (the manifest only documents
params).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class Param:
    """A typed, validated parameter declaration.

    Attributes:
        name: The key looked up in ``ctx.params``.
        type: Expected Python type (checked on read).
        default: Value used when the parameter is absent.
        choices: If set, the value must be one of these.
        validator: Optional extra predicate; returning ``False`` rejects the value.
    """

    name: str
    type: type
    default: object = None
    choices: tuple[object, ...] | None = None
    validator: Callable[[object], bool] | None = None

    def get(self, ctx: Any) -> object:  # noqa: ANN401 - ctx is any object exposing `.params`
        """Read this parameter from ``ctx.params``, applying type/choice/validator checks.

        Raises:
            ValueError: If the value has the wrong type, is not an allowed choice, or fails the
                validator.
        """
        params = getattr(ctx, "params", {})
        value = params.get(self.name, self.default)
        if value is not None and not isinstance(value, self.type):
            raise ValueError(
                f"parameter '{self.name}' must be {self.type.__name__}, got {type(value).__name__}",
            )
        if self.choices is not None and value not in self.choices:
            raise ValueError(f"parameter '{self.name}' must be one of {self.choices!r}")
        if self.validator is not None and not self.validator(value):
            raise ValueError(f"parameter '{self.name}' failed validation")
        return value


def param(
    name: str,
    type: type,
    *,
    default: object = None,
    choices: tuple[object, ...] | None = None,
    validator: Callable[[object], bool] | None = None,
) -> Param:
    """Declare a configurable parameter (see :class:`Param`)."""
    return Param(name=name, type=type, default=default, choices=choices, validator=validator)
