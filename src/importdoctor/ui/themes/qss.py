"""QSS templating: resolve ``{group.key}`` placeholders from :class:`ThemeTokens`.

Qt-free string transformation (no QApplication needed), so rendering is unit-testable. The
templater fails loudly on an unresolved placeholder so template/token drift is caught in tests
rather than producing a broken stylesheet at runtime. See
``docs/05-ui-ux/02-design-system-and-theming.md`` §2.
"""

from __future__ import annotations

import re
from importlib.resources import files

from importdoctor.ui.themes.tokens import Theme, ThemeTokens, tokens_for

_PLACEHOLDER = re.compile(r"\{([a-z0-9_.]+)\}")
_BASE_QSS_PACKAGE = "importdoctor.ui.themes"
_BASE_QSS_NAME = "base.qss"


def render_qss(template: str, tokens: ThemeTokens) -> str:
    """Substitute every ``{group.key}`` in ``template`` with the token's value.

    Raises:
        KeyError: If a placeholder has no matching token (template/token drift).
    """
    flat = tokens.flat()

    def _sub(match: re.Match[str]) -> str:
        key = match.group(1)
        try:
            return flat[key]
        except KeyError:
            raise KeyError(f"unknown theme token: {key!r}") from None

    return _PLACEHOLDER.sub(_sub, template)


def load_base_template() -> str:
    """Read the base QSS template packaged as ``importdoctor.ui.themes/base.qss``.

    Loaded via ``importlib.resources`` so it resolves identically from a source checkout, an
    installed wheel, and a PyInstaller/frozen bundle (no ``__file__``-relative paths).
    """
    return files(_BASE_QSS_PACKAGE).joinpath(_BASE_QSS_NAME).read_text(encoding="utf-8")


def build_stylesheet(selected: Theme, *, system_is_dark: bool = False) -> str:
    """Render the base template for a theme selection (resolving ``SYSTEM``)."""
    tokens = tokens_for(selected, system_is_dark=system_is_dark)
    return render_qss(load_base_template(), tokens)
