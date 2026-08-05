"""Built-in fixers.

Importing this package imports each fixer module, triggering their ``@register.fixer``
decorators so the fixers are collected for the default registry.
"""

from __future__ import annotations

from importdoctor.infrastructure.fixers import (
    non_printable,
    normalize,
    suggested_value,
    whitespace,
)

__all__ = ["non_printable", "normalize", "suggested_value", "whitespace"]
