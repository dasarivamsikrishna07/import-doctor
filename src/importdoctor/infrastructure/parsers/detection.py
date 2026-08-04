"""Encoding, delimiter, and header auto-detection for delimited text files.

Bounded, best-effort heuristics used by ``CsvParser.sniff`` (see
``docs/03-engine/09-parsers.md`` §5). None of these raise on malformed input; uncertainty
is reflected in the returned confidence.
"""

from __future__ import annotations

import csv
import io

from charset_normalizer import from_bytes

# Candidate delimiters, in preference order for ties.
_CANDIDATE_DELIMITERS: tuple[str, ...] = (",", ";", "\t", "|")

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
        rows = list(csv.reader(lines, delimiter=delimiter))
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


def detect_has_header(rows: list[list[str]]) -> bool:
    """Heuristic: a first row with no numeric-looking cells is likely a header.

    Defaults to ``True`` when ambiguous, matching the target audience's typical files.
    """
    if not rows:
        return True
    first_row = rows[0]
    return not any(_looks_numeric(cell) for cell in first_row)


def parse_rows(text: str, delimiter: str, limit: int) -> list[list[str]]:
    """Parse up to ``limit`` rows from ``text`` using ``delimiter`` (quote-aware)."""
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    rows: list[list[str]] = []
    for row in reader:
        rows.append(row)
        if len(rows) >= limit:
            break
    return rows
