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


#: Bytes that make a line blank. A line of only these carries no record, however many of them
#: a spreadsheet program left at the end of the file.
_BLANK = b"\r \t"


@dataclass(frozen=True, slots=True)
class SourceShape:
    """What a byte-level scan can say about a delimited file without parsing it."""

    #: Lines carrying something other than whitespace. Blank lines are excluded because no
    #: reader turns them into records: counting them made a file with trailing newlines report
    #: rows as missing, which is the kind of false alarm that teaches users to ignore the real one.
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
    lines = 0
    quotes = 0
    remainder = b""  # a line split across a chunk boundary
    with Path(path).open("rb") as handle:
        while True:
            block = handle.read(_SCAN_CHUNK)
            if not block:
                break
            # Count only lines with content. split() is a C-level operation, so this stays
            # cheap; the carried remainder keeps a line straddling a boundary counted once.
            *complete, remainder = (remainder + block).split(b"\n")
            lines += sum(1 for line in complete if line.strip(_BLANK))
            # Every quote, escaped or not. The escape form "" contributes two, and two never
            # changes parity, so the total's parity *is* the unescaped parity -- no pairing up
            # required. An earlier version tried to collapse "" per block and miscounted the
            # pairs straddling a block boundary, reporting an open quote on a 2.6 MB public
            # dataset whose quotes were perfectly balanced.
            quotes += block.count(quote)
    # A file not ending in a newline still holds a final record.
    if remainder.strip(_BLANK):
        lines += 1
    return SourceShape(
        physical_lines=lines,
        ends_inside_quote=quotes % 2 == 1,
        quote_free=quotes == 0,
    )


#: Encodings whose code units are wider than a byte. A scan that counts b"\n" and splits on it
#: cannot measure these: a UTF-16 file's byte-order mark and padding bytes put the count out by
#: one, which raised a false "rows are missing" error on perfectly good files.
_MULTIBYTE_PREFIXES = ("utf-16", "utf-32")


def is_byte_oriented(encoding: str | None) -> bool:
    """Whether a byte-level line scan can measure a file in this encoding."""
    if not encoding:
        return True
    lowered = encoding.lower().replace("_", "-")
    return not lowered.startswith(_MULTIBYTE_PREFIXES)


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
