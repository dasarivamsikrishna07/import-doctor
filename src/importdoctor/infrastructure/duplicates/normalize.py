"""Match-time normalization and composite-key hashing.

Pure, deterministic helpers per ``docs/03-engine/03-duplicate-detection.md`` §2-§3. Applied
only for matching — the staged data is never altered.
"""

from __future__ import annotations

import hashlib
import unicodedata
from collections.abc import Sequence

from importdoctor.domain.models.duplicates import NormalizationOptions
from importdoctor.domain.types import CellValue

_UNIT_SEP = "\x1f"  # U+001F — collision-resistant separator between key parts


def normalize(value: CellValue, options: NormalizationOptions) -> str:
    """Normalize a cell value to its match form per ``options`` (deterministic).

    Type-aware canonicalization currently normalizes integral floats (``1.0`` → ``"1"``);
    richer type-aware rules (phone/email/date) are a documented future extension.
    """
    if value is None:
        return ""
    # bool is not a float, so an integral-float canonicalization here never catches booleans.
    if options.type_aware and isinstance(value, float):
        text = str(int(value)) if value.is_integer() else repr(value)
    else:
        text = str(value)

    if options.trim:
        text = text.strip()
    if options.collapse_ws:
        text = " ".join(text.split())
    text = unicodedata.normalize(options.unicode_form, text)
    # Drop control/format characters (category starting with "C"), incl. zero-width.
    text = "".join(ch for ch in text if not unicodedata.category(ch).startswith("C"))
    if options.casefold:
        text = text.casefold()
    if options.strip_accents:
        decomposed = unicodedata.normalize("NFKD", text)
        text = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    if options.strip_punct:
        text = "".join(ch for ch in text if not unicodedata.category(ch).startswith("P"))
    return text


def composite_key(parts: Sequence[str]) -> bytes:
    """Hash normalized key parts into a 16-byte composite key (BLAKE2b, deterministic)."""
    payload = _UNIT_SEP.join(parts)
    return hashlib.blake2b(payload.encode("utf-8"), digest_size=16).digest()
