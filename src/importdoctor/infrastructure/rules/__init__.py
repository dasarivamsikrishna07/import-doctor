"""Built-in validation rules.

Importing this package imports each rule module, triggering their ``@register.rule``
decorators so the rules are collected for the default registry.
"""

from __future__ import annotations

from importdoctor.infrastructure.rules import (
    completeness,
    dates,
    non_printable,
    numbers,
    patterns,
    text_consistency,
    whitespace,
)

__all__ = [
    "completeness",
    "dates",
    "non_printable",
    "numbers",
    "patterns",
    "text_consistency",
    "whitespace",
]
