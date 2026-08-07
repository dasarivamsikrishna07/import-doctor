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


#: Above this share of NUL bytes the sample is not text in any encoding. NUL is legal in a
#: handful of encodings as a padding byte, so a small tolerance avoids rejecting UTF-16 that
#: reached here without its byte-order mark.
_MAX_NUL_SHARE = 0.05
#: C0 control characters that never occur in delimited text. Tab, newline and carriage return
#: are excluded because they are exactly the ones that do.
_CONTROL_BYTES = frozenset(set(range(0, 9)) | set(range(11, 13)) | set(range(14, 32)))
_MAX_CONTROL_SHARE = 0.10


def looks_like_text(sample: bytes) -> bool:
    """Whether a byte sample is plausibly a text file at all.

    Detection will name an encoding for anything — a PDF header came back as ``big5`` with full
    confidence, and 4 KB of packed integers parsed into "8 rows". Without this gate the product
    presents binary rubbish as data and runs validation rules against it, which is a more
    convincing failure than refusing the file would ever be.
    """
    if not sample:
        return True  # emptiness is handled as an empty result, not as a wrong file type
    for bom, _ in _BOMS:
        if sample.startswith(bom):
            return True  # a byte-order mark settles it
    if _looks_like_utf16(sample):
        # Settled: half of a UTF-16 sample is NUL by construction, and NUL is a control byte, so
        # running the checks below would reject every BOM-less UTF-16 file as binary.
        return True
    if sample.count(0) / len(sample) > _MAX_NUL_SHARE:
        return False
    if _has_binary_signature(sample):
        return False
    controls = sum(1 for byte in sample if byte in _CONTROL_BYTES)
    return controls / len(sample) <= _MAX_CONTROL_SHARE


#: Leading bytes of formats a user picks by mistake. A PDF is mostly printable ASCII in its
#: header, so byte statistics alone read it as text and it parsed into "3 rows"; the signature
#: settles what the statistics cannot.
_BINARY_SIGNATURES: tuple[bytes, ...] = (
    b"%PDF-",  # PDF
    b"PK\x03\x04",  # zip, xlsx, docx, odf
    b"\x89PNG",
    b"GIF8",
    b"\xff\xd8\xff",  # JPEG
    b"\x1f\x8b",  # gzip
    b"BM",  # bitmap
    b"\xd0\xcf\x11\xe0",  # legacy Office compound file (.xls, .doc)
    b"SQLite format 3",
    b"\x7fELF",
    b"MZ",  # Windows executable
    b"Rar!",
    b"7z\xbc\xaf",
)


def _has_binary_signature(sample: bytes) -> bool:
    """Whether the sample opens with a well-known non-text format's magic bytes."""
    return any(sample.startswith(signature) for signature in _BINARY_SIGNATURES)


def _looks_like_utf16(sample: bytes) -> bool:
    """UTF-16 without a BOM: ASCII text leaves a NUL in every other byte, consistently."""
    if len(sample) < 4:
        return False
    evens = sample[0::2].count(0)
    odds = sample[1::2].count(0)
    half = len(sample) // 2
    return max(evens, odds) > half * 0.8 and min(evens, odds) < half * 0.2


def detect_encoding(sample: bytes) -> tuple[str, float]:
    """Return ``(encoding, confidence)`` for a byte sample.

    A byte-order mark is authoritative. Otherwise ``charset-normalizer`` chooses, with
    UTF-8 as the fallback.
    """
    for bom, encoding in _BOMS:
        if sample.startswith(bom):
            return encoding, 1.0
    for candidate in _ranked_candidates(sample):
        if _decodes_as_delimited_text(sample, candidate):
            return _widen_ascii(candidate)
    # Nothing verified. latin-1 maps all 256 byte values, so it can never raise: the worst case
    # is a wrong-looking character rather than a file that will not open.
    #
    # Not cp1252, which was used here before and is *not* total -- it has no mapping for 0x81,
    # 0x8d, 0x8f, 0x90 or 0x9d, and a file containing one raised UnicodeDecodeError out of the
    # reader. A fallback whose whole purpose is never to fail must actually never fail.
    return "latin-1", 0.0


def _ranked_candidates(sample: bytes) -> list[str]:
    """Detector guesses first, then the encodings that cover most real-world exports."""
    ordered: list[str] = []
    for match in from_bytes(sample):
        encoding = (match.encoding or "").replace("_", "-")
        if encoding and encoding not in ordered:
            ordered.append(encoding)
    for fallback in ("utf-8", "cp1252", "latin-1"):
        if fallback not in ordered:
            ordered.append(fallback)
    return ordered


def _decodes_as_delimited_text(sample: bytes, encoding: str) -> bool:
    """Whether decoding with ``encoding`` yields something that looks like a delimited file.

    charset-normalizer is confident on short samples and sometimes wrong: sixteen bytes of
    Latin-1 came back as ``utf-16-be`` with confidence 1.0, decoded to unrelated characters, and
    produced a table with no rows at all. Detection is now required to demonstrate that its
    answer parses, not merely that it is willing to give one.
    """
    try:
        text = sample.decode(encoding)
    except (UnicodeDecodeError, LookupError):
        return False
    if not text:
        return False
    # A short final line may be cut off by the sniff budget, so judge only complete lines.
    complete = text[: text.rfind("\n") + 1] if "\n" in text else text
    if not complete:
        return False
    printable = sum(1 for ch in complete if ch.isprintable() or ch in "\r\n\t")
    if printable / len(complete) < 0.95:
        return False
    return any(sep in complete for sep in _CANDIDATE_DELIMITERS)


def _widen_ascii(encoding: str) -> tuple[str, float]:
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
