"""Deterministic, seeded dirty-data generators for benchmarks (CSV / JSON / XML).

Reproducible from ``(rows, seed)`` alone — no RNG state leaks and no wall-clock — so a dataset
can always be regenerated instead of committed (keeps the repo small; ADR-001 determinism). The
rows carry the realistic-workload "dirtiness" named in the performance doc §6: leading/trailing
whitespace, mixed casing, empty required values, and exact duplicate rows.
"""

from __future__ import annotations

import json
import random
from dataclasses import dataclass
from pathlib import Path
from xml.sax.saxutils import escape

COLUMNS = ("id", "name", "email", "city", "amount")


@dataclass(frozen=True)
class SizeTier:
    """A named benchmark size tier (performance doc §6)."""

    label: str
    rows: int


XS = SizeTier("XS", 10_000)
S = SizeTier("S", 100_000)
M = SizeTier("M", 1_000_000)
L = SizeTier("L", 5_000_000)

_CITIES = ("Denver", "austin", " Reno ", "MIAMI", "boise", "")
_NAMES = ("alice", "Bob ", " CAROL", "dave", "Eve", "")


def _row(index: int, rng: random.Random) -> tuple[str, str, str, str, str]:
    name = _NAMES[index % len(_NAMES)]
    city = _CITIES[index % len(_CITIES)]
    # Deterministically empty out ~1/17 emails (missing-required dirtiness).
    email = "" if index % 17 == 0 else f"user{index}@example.com"
    amount = f"{rng.randint(0, 100_000) / 100:.2f}"
    return (str(index), name, email, city, amount)


def _rows(rows: int, seed: int) -> list[tuple[str, str, str, str, str]]:
    rng = random.Random(seed)
    out = [_row(i, rng) for i in range(rows)]
    # Inject exact duplicate rows (~1/50) by repeating an earlier row verbatim.
    for i in range(50, rows, 50):
        out[i] = out[i - 1]
    return out


def generate_csv(path: str | Path, rows: int, *, seed: int = 1234) -> Path:
    """Write a dirty CSV of ``rows`` rows deterministically; return the path."""
    target = Path(path)
    lines = [",".join(COLUMNS)]
    lines.extend(",".join(_quote_csv(cell) for cell in row) for row in _rows(rows, seed))
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return target


def _quote_csv(cell: str) -> str:
    if any(ch in cell for ch in (",", '"', "\n")):
        return '"' + cell.replace('"', '""') + '"'
    return cell


def generate_json(path: str | Path, rows: int, *, seed: int = 1234) -> Path:
    """Write a dirty JSON array of record objects deterministically; return the path."""
    target = Path(path)
    records = [dict(zip(COLUMNS, row, strict=True)) for row in _rows(rows, seed)]
    target.write_text(json.dumps(records), encoding="utf-8")
    return target


def generate_xml(path: str | Path, rows: int, *, seed: int = 1234) -> Path:
    """Write a dirty XML document (``<rows><row>...</row></rows>``); return the path."""
    target = Path(path)
    parts = ['<?xml version="1.0" encoding="UTF-8"?>', "<rows>"]
    for row in _rows(rows, seed):
        cells = "".join(
            f"<{col}>{escape(val)}</{col}>" for col, val in zip(COLUMNS, row, strict=True)
        )
        parts.append(f"<row>{cells}</row>")
    parts.append("</rows>")
    target.write_text("\n".join(parts), encoding="utf-8")
    return target
