"""Exact duplicate detection via composite-key hashing.

Single streaming pass per ``docs/03-engine/03-duplicate-detection.md`` §3: normalize the
selected key columns, hash them into a composite key, and group rows sharing a key. Output is
deterministic (stable group ids and ordering). Fuzzy detection (§4-§6) is a documented future
extension — this engine exposes the same shape so the fuzzy tier can plug in later.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence

from importdoctor.constants import DATASET_CHUNK_ROWS
from importdoctor.domain.errors import OperationCancelled
from importdoctor.domain.models.dataset import Dataset
from importdoctor.domain.models.duplicates import (
    DuplicateGroup,
    DuplicateMember,
    MatchKind,
    NormalizationOptions,
    RepresentativeStrategy,
)
from importdoctor.domain.ports import CancellationToken
from importdoctor.infrastructure.duplicates.normalize import composite_key, normalize

DEFAULT_RULE_ID = "uniqueness.duplicate_key"


class ExactDuplicateDetector:
    """Finds exact (post-normalization) duplicate groups over selected key columns.

    Implements the ``DuplicateDetector`` port. ``rule_id`` and ``chunk_rows`` are constructor
    options so ``detect`` matches the port signature exactly.
    """

    def __init__(
        self, rule_id: str = DEFAULT_RULE_ID, chunk_rows: int = DATASET_CHUNK_ROWS
    ) -> None:
        self._rule_id = rule_id
        self._chunk_rows = chunk_rows

    def detect(
        self,
        dataset: Dataset,
        key_columns: Sequence[str],
        cancel: CancellationToken,
        options: NormalizationOptions | None = None,
        representative: RepresentativeStrategy = RepresentativeStrategy.FIRST,
    ) -> list[DuplicateGroup]:
        """Return exact duplicate groups (groups of ≥2 rows sharing a composite key)."""
        options = options or NormalizationOptions()
        columns = tuple(key_columns) if key_columns else tuple(c.name for c in dataset.columns)
        buckets: dict[bytes, list[int]] = {}

        for chunk in dataset.chunks(self._chunk_rows):
            if cancel.is_cancelled():
                raise OperationCancelled("Duplicate detection was cancelled.")
            for offset in range(chunk.n_rows):
                parts = [normalize(chunk.data[col][offset], options) for col in columns]
                buckets.setdefault(composite_key(parts), []).append(chunk.start_row + offset)

        groups = [
            self._build_group(dataset, sorted(rows), columns, representative, self._rule_id)
            for rows in buckets.values()
            if len(rows) >= 2
        ]
        groups.sort(key=lambda g: g.members[0].row_index)
        return groups

    def _build_group(
        self,
        dataset: Dataset,
        rows: list[int],
        columns: tuple[str, ...],
        representative: RepresentativeStrategy,
        rule_id: str,
    ) -> DuplicateGroup:
        members = tuple(DuplicateMember(row_index=row, similarity_to_rep=1.0) for row in rows)
        return DuplicateGroup(
            group_id=_group_id(rows),
            kind=MatchKind.EXACT,
            key_columns=columns,
            representative=self._representative(dataset, rows, representative),
            members=members,
            confidence=1.0,
            rule_id=rule_id,
        )

    def _representative(
        self, dataset: Dataset, rows: list[int], strategy: RepresentativeStrategy
    ) -> int:
        if strategy is RepresentativeStrategy.FIRST:
            return rows[0]
        if strategy is RepresentativeStrategy.LAST:
            return rows[-1]
        names = [c.name for c in dataset.columns]
        if strategy is RepresentativeStrategy.MOST_COMPLETE:
            # Most non-empty cells wins; ties → lowest row index.
            return max(rows, key=lambda r: (_non_empty_count(dataset, r, names), -r))
        # LONGEST: greatest combined field length; ties → lowest row index.
        return max(rows, key=lambda r: (_combined_length(dataset, r, names), -r))


def _non_empty_count(dataset: Dataset, row: int, names: list[str]) -> int:
    return sum(1 for name in names if _present(dataset.get(row, name)))


def _combined_length(dataset: Dataset, row: int, names: list[str]) -> int:
    return sum(
        len(str(dataset.get(row, name))) for name in names if _present(dataset.get(row, name))
    )


def _present(value: object) -> bool:
    return value is not None and value != ""


def _group_id(rows: Sequence[int]) -> str:
    payload = ",".join(str(r) for r in rows).encode("utf-8")
    return hashlib.blake2b(payload, digest_size=8).hexdigest()
