"""Shared presentation helpers for turning engine values into what a user reads.

Display-only concerns live here so every screen tells the same story: the grid, the issue list
and the diff must not disagree about which row is which.
"""

from __future__ import annotations

# Whitespace a user cannot see but a fix acted on; shown as a symbol so a before/after pair does
# not look identical.
_VISIBLE_SPACE = "·"  # MIDDLE DOT
_VISIBLE_TAB = "→"  # RIGHTWARDS ARROW


def row_number(row: int) -> int:
    """The 1-based number a user counts by, from a 0-based engine row.

    People number the records in a file from one, and a spreadsheet has no row zero. Reporting
    "row 0" for the first record sent them looking for a row that does not exist.
    """
    return row + 1


def visible_whitespace(text: str) -> str:
    """Make leading/trailing whitespace visible without altering the value itself.

    A whitespace fix showed ``Grace`` -> ``Grace`` in the diff: the change was real but invisible,
    so the app looked like it had done nothing. Only the edges are marked -- spaces between words
    are ordinary text and marking them would make every sentence unreadable.
    """
    if not text or not (text[0].isspace() or text[-1].isspace()):
        return text
    stripped = text.strip()
    lead = text[: len(text) - len(text.lstrip())]
    trail = text[len(text.rstrip()) :]
    return f"{_mark(lead)}{stripped}{_mark(trail)}"


def _mark(run: str) -> str:
    return "".join(_VISIBLE_TAB if ch == "\t" else _VISIBLE_SPACE for ch in run)
