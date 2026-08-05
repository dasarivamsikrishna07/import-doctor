"""Built-in validation rules.

Importing this package imports each rule module, triggering their ``@register.rule``
decorators so the rules are collected for the default registry.
"""

from __future__ import annotations

from importdoctor.infrastructure.rules import (
    non_printable,
    patterns,
    required_field,
    whitespace,
)

__all__ = ["non_printable", "patterns", "required_field", "whitespace"]
