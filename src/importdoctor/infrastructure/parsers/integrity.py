"""Checks that the rows handed to the user are the rows that were in the file.

A parser can be entirely correct by the rules of the format and still hand back something the
user did not mean. The clearest case is an unterminated quote: by RFC 4180 a quoted field may
span newlines, so a single stray ``"`` legitimately swallows every following line into one
value. The reader is behaving correctly; the result is silently missing records.

Nothing here changes how a file is parsed — altering quote handling would break the multi-line
values that make quoting worth having. These functions only *notice*, so the reader can say so.

Everything is byte-level and uses C-speed primitives (``count``, ``replace``) rather than a
per-character loop, so the cost stays negligible beside the parse itself.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

#: Read the file in slices rather than whole: rule 12 forbids pulling a large file into memory
#: just to measure it.
_SCAN_CHUNK = 1 << 20


@dataclass(frozen=True, slots=True)
class SourceShape:
    """What a byte-level scan can say about a delimited file without parsing it."""

    #: Newline count. An upper bound on the record count: quoted values may contain newlines.
    physical_lines: int
    #: True when the file ends with an open quoted field, i.e. an odd number of unescaped quotes.
    ends_inside_quote: bool
    #: True when the file contains no quote character at all, which makes ``physical_lines`` an
    #: exact record count and so lets rows be reconciled precisely.
    quote_free: bool


def scan_source_shape(path: str, quote_char: str = '"') -> SourceShape:
    """Measure a delimited file's shape without parsing it.

    Quote parity is counted after removing doubled quotes (``""``), which are the escape form
    and always balanced, so an odd remainder means a field was opened and never closed.
    """
    quote = quote_char.encode("utf-8", errors="replace")[:1] or b'"'
    doubled = quote * 2
    newlines = 0
    quotes = 0
    trailing_quote = False  # a quote split across a chunk boundary
    last_byte = b""
    with Path(path).open("rb") as handle:
        while True:
            block = handle.read(_SCAN_CHUNK)
            if not block:
                break
            last_byte = block[-1:]
            newlines += block.count(b"\n")
            # Stitch a doubled quote that straddles the boundary back together before collapsing.
            if trailing_quote:
                block = quote + block
            collapsed = block.replace(doubled, b"")
            quotes += collapsed.count(quote)
            trailing_quote = collapsed.endswith(quote) and block.endswith(quote)
    # A file not ending in a newline still holds a final record.
    if last_byte and last_byte != b"\n":
        newlines += 1
    return SourceShape(
        physical_lines=newlines,
        ends_inside_quote=quotes % 2 == 1,
        quote_free=quotes == 0,
    )


def expected_data_rows(shape: SourceShape, *, has_header: bool) -> int | None:
    """How many data rows the file should yield, or ``None`` when it cannot be known exactly.

    Only a quote-free file gives an exact answer: with quotes present, a newline may legitimately
    sit inside a value, and guessing would raise false alarms on correctly-parsed files. Refusing
    to answer is better than answering wrongly — a spurious "rows were lost" warning would teach
    users to ignore the real one.
    """
    if not shape.quote_free:
        return None
    rows = shape.physical_lines - (1 if has_header else 0)
    return max(rows, 0)
