"""Accessibility helpers: accessible names/roles, focus order, and font scaling (Module 35).

Small, reusable utilities toward WCAG 2.2 AA (see ``docs/05-ui-ux/05-accessibility.md``): set
accessible names/descriptions for the Qt accessibility tree (screen readers), pin explicit tab
order for composite widgets, and apply the font-scale setting (0.8x-2.0x) as an absolute size so
repeated application never compounds.
"""

from __future__ import annotations

from collections.abc import Sequence
from itertools import pairwise

from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication, QWidget

FONT_SCALE_MIN = 0.8
FONT_SCALE_MAX = 2.0
_BASE_POINT_SIZE = 10.0


def set_accessible(widget: QWidget, name: str, description: str = "") -> None:
    """Set the accessible name (and optional description) for screen readers."""
    widget.setAccessibleName(name)
    if description:
        widget.setAccessibleDescription(description)


def set_tab_order(widgets: Sequence[QWidget]) -> None:
    """Pin an explicit Tab/Shift+Tab order so focus never relies on construction order."""
    for first, second in pairwise(widgets):
        QWidget.setTabOrder(first, second)


def apply_font_scale(
    app: QApplication, scale: float, *, base_point_size: float = _BASE_POINT_SIZE
) -> float:
    """Apply an absolute UI font size of ``base_point_size * clamp(scale)``; return the clamp.

    Clamped to ``[0.8, 2.0]`` (WCAG 1.4.4 up-to-200 percent). Absolute sizing avoids compounding
    when called repeatedly.
    """
    clamped = min(FONT_SCALE_MAX, max(FONT_SCALE_MIN, scale))
    font: QFont = app.font()
    font.setPointSizeF(base_point_size * clamped)
    app.setFont(font)
    return clamped
