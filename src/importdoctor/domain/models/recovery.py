"""Crash-recovery value objects: the write-ahead journal record and read result.

A :class:`JournalRecord` is the durable description of one committed fix transaction (a single
or bulk Apply — one undoable unit; see ``docs/03-engine/07-undo-redo.md``). The recovery
journal is an append-only log of these records; replaying them in ``seq`` order against a fresh
re-parse of the untouched source reconstructs the last committed state (deterministic — ADR-001).

Only references and value-level before/after edits are stored, never the source data. See
``docs/02-architecture/08-crash-recovery.md`` §4.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from importdoctor.domain.models.fix import CellEdit
from importdoctor.domain.models.session import _cell_edit_from_dict, _cell_edit_to_dict

RECOVERY_FORMAT_VERSION = 1
"""On-disk format version for a journal record line. Bumped only on a breaking change."""


@dataclass(frozen=True, slots=True)
class JournalRecord:
    """One committed fix transaction, as journaled for write-ahead durability.

    Attributes:
        seq: Monotonic, 1-based transaction sequence number (replay order).
        label: Plain-language action name (mirrors the undo-stack label).
        edits: The value-level cell edits committed by this transaction.
        rule_id: The rule that produced the fix, if any (``None`` for manual edits).
    """

    seq: int
    label: str
    edits: tuple[CellEdit, ...]
    rule_id: str | None = None

    def to_dict(self) -> dict[str, object]:
        """Serialize to a JSON-safe dict (embeds ``format_version`` and an ``op_count``)."""
        return {
            "format_version": RECOVERY_FORMAT_VERSION,
            "seq": self.seq,
            "label": self.label,
            "rule_id": self.rule_id,
            "op_count": len(self.edits),
            "ops": [_cell_edit_to_dict(edit) for edit in self.edits],
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> JournalRecord:
        """Reconstruct a record from :meth:`to_dict` output.

        Raises:
            KeyError, TypeError, ValueError: On a malformed payload (caller decides policy;
                the journal adapter treats a malformed trailing line as a torn write).
        """
        seq = data["seq"]
        if isinstance(seq, bool) or not isinstance(seq, int):
            raise TypeError("journal record 'seq' must be an integer")
        label = data["label"]
        if not isinstance(label, str):
            raise TypeError("journal record 'label' must be a string")
        rule_id = data.get("rule_id")
        if rule_id is not None and not isinstance(rule_id, str):
            raise TypeError("journal record 'rule_id' must be a string or null")
        ops = data["ops"]
        if not isinstance(ops, Sequence) or isinstance(ops, (str, bytes)):
            raise TypeError("journal record 'ops' must be an array")
        edits = tuple(_cell_edit_from_dict(_as_op_mapping(op)) for op in ops)
        return cls(seq=seq, label=label, edits=edits, rule_id=rule_id)


def _as_op_mapping(value: object) -> Mapping[str, object]:
    if not isinstance(value, Mapping):
        raise TypeError("each journal op must be an object")
    return value


@dataclass(frozen=True, slots=True)
class JournalReadResult:
    """The outcome of replaying a journal file.

    Attributes:
        records: The valid, checksum-verified records in ``seq`` order.
        partial: True if a torn/corrupt trailing line was dropped (recovery is incomplete).
        recovered_count: Number of records recovered (``len(records)``), for the restore prompt.
    """

    records: tuple[JournalRecord, ...]
    partial: bool

    @property
    def recovered_count(self) -> int:
        """Number of committed transactions recovered from the journal."""
        return len(self.records)
