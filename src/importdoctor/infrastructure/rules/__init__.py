"""Built-in validation rules.

Importing this package imports each rule module, triggering their ``@register.rule``
decorators so the rules are collected for the default registry.
"""

from __future__ import annotations

from importdoctor.infrastructure.rules import (
    business,
    completeness,
    dates,
    non_printable,
    numbers,
    patterns,
    structure,
    text_consistency,
    uniqueness,
    whitespace,
)

__all__ = [
    "business",
    "completeness",
    "dates",
    "non_printable",
    "numbers",
    "patterns",
    "structure",
    "text_consistency",
    "uniqueness",
    "whitespace",
]
