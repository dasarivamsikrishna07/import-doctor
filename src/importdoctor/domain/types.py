"""Shared domain type aliases.

These give domain vocabulary to primitive types so signatures read meaningfully. See
``docs/06-development/02-coding-standards.md`` §3 and ``docs/02-architecture/02-domain-model.md``.
"""

from __future__ import annotations

type CellValue = str | int | float | bool | None
"""The only value types the pure domain knows.

Adapters normalize source values into this set; rich types (dates, decimals) are
represented canonically as ``str``/number so the core stays free of heavy dependencies.
"""

type RowIndex = int
"""A 0-based absolute row index into a :class:`~importdoctor.domain.models.dataset.Dataset`."""

type ColumnId = str
"""A column's stable identity — its name, not its positional index."""

type ColumnRef = str | int
"""A way to address a column in a :class:`Dataset`: its name (``str``, the stable identity)
or its current positional index (``int``). Name-based references survive column reordering;
index-based access is offered for columnar-performance call sites that hold an index."""

type ChunkSize = int
"""The number of rows in a streaming row-window."""
