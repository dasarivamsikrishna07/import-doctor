"""Shared exporter helpers: atomic writes, column resolution, formula sanitization."""

from __future__ import annotations

import os
import re
import uuid
from collections.abc import Iterator, Sequence
from pathlib import Path
from types import TracebackType
from typing import BinaryIO

from importdoctor.domain.errors import ExportError
from importdoctor.domain.models.dataset import Dataset
from importdoctor.domain.models.export import ExportOptions, FormulaSafety

_RISKY_PREFIXES = frozenset({"=", "+", "-", "@", "\t", "\r"})

#: A value that is wholly a number. Deliberately strict: no thousands separators, no whitespace,
#: nothing trailing -- so only values a spreadsheet reads as a number qualify for the exemption.
_PLAIN_NUMBER = re.compile(r"[+-]?\d+(?:\.\d+)?")

#: A sign followed only by digits, spaces, brackets, separators and an optional exponent: the
#: shape of a phone number, a European decimal, or a value in scientific notation. Nothing here
#: can name a function, reference a cell or open a DDE channel, so no formula can execute however
#: a spreadsheet parses it (see §11). "e" is admitted only as an exponent marker before digits,
#: never as the start of a name.
#:
#: Scientific notation and comma decimals were missing and got quoted: a research dataset exported
#: -7.56480581685e-05 as '-7.56480581685e-05, and a sales export did the same to -93,4724.
_INERT_AFTER_SIGN = re.compile(r"[+-][\d ()./,\-]*(?:[eE][+-]?\d+)?")


class AtomicWriter:
    """Context manager yielding a binary handle to a temp file, atomically renamed on success.

    The temp file is created in the destination directory so ``os.replace`` is a same-filesystem
    atomic rename. On error/cancellation the temp file is removed and the target is untouched.
    """

    def __init__(self, path: str, overwrite: bool) -> None:
        self._final = Path(path)
        self._overwrite = overwrite
        self._tmp = self._final.parent / f".importdoctor-{uuid.uuid4().hex}.tmp"
        self._fh: BinaryIO | None = None
        self._committed = False

    def __enter__(self) -> BinaryIO:
        if self._final.exists() and not self._overwrite:
            raise ExportError(f"{self._final.name} already exists.", detail=str(self._final))
        self._fh = self._tmp.open("wb")
        return self._fh

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        try:
            if self._fh is not None:
                self._fh.flush()
                os.fsync(self._fh.fileno())
                self._fh.close()
            if exc_type is None:
                os.replace(self._tmp, self._final)
                self._committed = True
        finally:
            if not self._committed:
                self._tmp.unlink(missing_ok=True)


def resolve_columns(dataset: Dataset, options: ExportOptions) -> tuple[str, ...]:
    """Return the output column order from ``include_columns``/``column_order`` (default: all)."""
    all_names = [c.name for c in dataset.columns]
    names = list(options.include_columns) if options.include_columns is not None else all_names
    if options.column_order is not None:
        ordered = [c for c in options.column_order if c in names]
        ordered += [c for c in names if c not in options.column_order]
        names = ordered
    missing = [c for c in names if c not in all_names]
    if missing:
        raise ExportError(f"Unknown export column(s): {', '.join(missing)}")
    return tuple(names)


def iter_rows(dataset: Dataset, columns: Sequence[str], chunk_rows: int) -> Iterator[list[object]]:
    """Stream rows as lists of values in ``columns`` order."""
    for chunk in dataset.chunks(chunk_rows):
        for offset in range(chunk.n_rows):
            yield [chunk.data[name][offset] for name in columns]


def sanitize_formula(text: str, mode: FormulaSafety) -> tuple[str, bool]:
    """Neutralize a formula-injection-risky cell. Returns ``(text, was_sanitized)``."""
    if mode is FormulaSafety.NONE or not text or text[0] not in _RISKY_PREFIXES:
        return text, False
    if _PLAIN_NUMBER.fullmatch(text) or _INERT_AFTER_SIGN.fullmatch(text):
        # Neither can execute anything. A number is read as a number; a signed run of digits,
        # spaces and brackets has no function name, no cell reference and no DDE pipe, so there
        # is no formula for a spreadsheet to run. Quoting them protected nobody and corrupted
        # the data: an accounting export came back with '-150.00, and every international phone
        # number in a CRM export came back as '+44 20 7946 0958 (see §11).
        #
        # Anything carrying a letter, "!" or "|" is still neutralised, which is every published
        # injection payload: =cmd|' /C calc'!A0, +cmd|..., @SUM(...)*cmd|...
        return text, False
    if mode is FormulaSafety.PREFIX_TAB:
        return "\t" + text, True
    # PREFIX_QUOTE and ESCAPE both render the leading character inert via a leading apostrophe.
    return "'" + text, True
