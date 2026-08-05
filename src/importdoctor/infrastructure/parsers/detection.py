"""Encoding, delimiter, and header auto-detection for delimited text files.

Bounded, best-effort heuristics used by ``CsvParser.sniff`` (see
``docs/03-engine/09-parsers.md`` §5). None of these raise on malformed input; uncertainty
is reflected in the returned confidence.
"""

from __future__ import annotations

import csv
import io
import re
from collections.abc import Iterator

from charset_normalizer import from_bytes

# Candidate delimiters, in preference order for ties.
_CANDIDATE_DELIMITERS: tuple[str, ...] = (",", ";", "\t", "|")

#: A run of digits with a meaningful leading zero — an identifier, never a number.
_LEADING_ZERO = re.compile(r"^0\d+$")

# stdlib csv refuses fields beyond a global limit (131072 by default) and raises. Real exports
# carry single fields far larger than that — notes columns, embedded JSON, base64 blobs — and
# sniffing them must not blow up, so raise the ceiling once at import.
_FIELD_SIZE_LIMIT = 32 * 1024 * 1024
try:
    csv.field_size_limit(_FIELD_SIZE_LIMIT)
except OverflowError:  # pragma: no cover - platform-dependent C long size
    pass

# Byte-order marks mapped to their Python codec name.
_BOMS: tuple[tuple[bytes, str], ...] = (
    (b"\xef\xbb\xbf", "utf-8-sig"),
    (b"\xff\xfe\x00\x00", "utf-32"),
    (b"\x00\x00\xfe\xff", "utf-32"),
    (b"\xff\xfe", "utf-16"),
    (b"\xfe\xff", "utf-16"),
)


def detect_encoding(sample: bytes) -> tuple[str, float]:
    """Return ``(encoding, confidence)`` for a byte sample.

    A byte-order mark is authoritative. Otherwise ``charset-normalizer`` chooses, with
    UTF-8 as the fallback.
    """
    for bom, encoding in _BOMS:
        if sample.startswith(bom):
            return encoding, 1.0
    best = from_bytes(sample).best()
    if best is None:
        return "utf-8", 0.0
    encoding = (best.encoding or "utf-8").replace("_", "-")
    if encoding == "ascii":
        # ``sample`` is only the file's first SNIFF_BUDGET_BYTES, so an all-ASCII prefix says
        # nothing about the rest — real exports routinely stay ASCII for megabytes and then hit
        # an accented name. ASCII is a strict subset of UTF-8, so widening decodes the sampled
        # bytes identically while surviving non-ASCII later in the file; committing to "ascii"
        # instead makes the full read raise UnicodeDecodeError.
        return "utf-8", 1.0
    return encoding, 1.0


def detect_delimiter(text: str) -> tuple[str, float]:
    """Return ``(delimiter, confidence)`` by column-count consistency over the sample."""
    lines = [line for line in text.splitlines() if line.strip()][:50]
    if not lines:
        return ",", 0.0

    best_delimiter = ","
    best_score = 0.0
    for delimiter in _CANDIDATE_DELIMITERS:
        try:
            rows = list(csv.reader(lines, delimiter=delimiter))
        except csv.Error:
            continue  # this delimiter cannot frame the sample; try the next one
        counts = [len(row) for row in rows]
        modal = max(set(counts), key=counts.count)
        if modal <= 1:
            continue
        consistency = counts.count(modal) / len(counts)
        score = consistency * modal
        if score > best_score:
            best_delimiter, best_score = delimiter, score

    confidence = min(1.0, best_score / max(1, len(lines))) if best_score else 0.0
    return best_delimiter, confidence


def _looks_numeric(value: str) -> bool:
    candidate = value.strip().replace(",", "")
    if not candidate:
        return False
    try:
        float(candidate)
    except ValueError:
        return False
    return True


def detect_text_columns(rows: list[list[str]], has_header: bool) -> tuple[str, ...]:
    """Columns holding leading-zero identifiers, which must never be inferred as numbers.

    ``01234`` is a ZIP code and ``0044123`` is a phone number; reading either as an integer
    silently deletes the leading zero and corrupts the value with nothing to show the user.
    Spec §8 calls this out as a primary concern for the finance/HR/ERP audience, so any column
    with such a value in the sample is pinned to text.
    """
    if not rows:
        return ()
    width = max(len(row) for row in rows)
    header = list(rows[0]) if has_header else [f"f{i}" for i in range(width)]
    body = rows[1:] if has_header else rows
    flagged: list[str] = []
    for index, name in enumerate(header):
        if any(_LEADING_ZERO.match(row[index].strip()) for row in body if index < len(row)):
            flagged.append(name)
    return tuple(flagged)


def detect_has_header(rows: list[list[str]]) -> bool:
    """Heuristic: a first row with no numeric-looking cells is likely a header.

    Defaults to ``True`` when ambiguous, matching the target audience's typical files.
    """
    if not rows:
        return True
    first_row = rows[0]
    return not any(_looks_numeric(cell) for cell in first_row)


def parse_rows(text: str, delimiter: str, limit: int) -> list[list[str]]:
    """Parse up to ``limit`` rows from ``text`` using ``delimiter`` (quote-aware).

    Never raises (module contract). ``csv`` rejects a bare ``\\r`` line ending outside a quoted
    field — classic-Mac exports still exist — so on failure the sample is re-read line-wise,
    which loses newlines inside quoted fields but keeps sniffing alive.
    """
    try:
        return _take(csv.reader(io.StringIO(text, newline=""), delimiter=delimiter), limit)
    except csv.Error:
        try:
            return _take(csv.reader(text.splitlines(), delimiter=delimiter), limit)
        except csv.Error:
            return []


def _take(reader: Iterator[list[str]], limit: int) -> list[list[str]]:
    rows: list[list[str]] = []
    for row in reader:
        rows.append(row)
        if len(rows) >= limit:
            break
    return rows
