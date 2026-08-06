"""Tests for the shared presentation helpers (row numbering, visible whitespace)."""

from __future__ import annotations

from importdoctor.ui.display import row_number, visible_whitespace


def test_rows_are_numbered_from_one() -> None:
    """A spreadsheet has no row zero; reporting one sent users hunting for it."""
    assert row_number(0) == 1
    assert row_number(9) == 10


def test_edge_whitespace_is_made_visible() -> None:
    """A trim fix showed 'Grace' -> 'Grace' in the diff and looked like it did nothing."""
    assert visible_whitespace("Grace ") == "Grace·"
    assert visible_whitespace(" Grace") == "·Grace"
    assert visible_whitespace("\tGrace  ") == "→Grace··"


def test_interior_whitespace_is_left_alone() -> None:
    """Spaces between words are ordinary text; marking them would make sentences unreadable."""
    assert visible_whitespace("Bob   Green") == "Bob   Green"
    assert visible_whitespace("Grace") == "Grace"
    assert visible_whitespace("") == ""
