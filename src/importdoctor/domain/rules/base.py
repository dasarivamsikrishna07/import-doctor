"""Rule and Fixer contracts, metadata, work units, and built-in registration.

Implements the richer, metadata-based design from ``docs/03-engine/01-rule-engine.md`` and
``docs/03-engine/06-fix-engine.md`` (adopted 2026-06-28, superseding the lean ports-catalog
shapes). Pure domain — stdlib + ``typing`` only.

Reconciliation notes:
- ``RuleScope`` (defined here) is the rule "category"; values match the rule-engine doc's
  ``RuleCategory``. ``RuleMetadata.dimension`` reuses :class:`Dimension`.
- ``Fix.location`` reuses :class:`CellRef` (the doc's ``CellLocation``).
- Built-ins self-register at import time via ``@register.rule`` / ``@register.fixer``; the
  composition root collects them with :func:`iter_builtin_rules` / :func:`iter_builtin_fixers`.
  (The ``group=`` form in the doc is illustrative.)
"""

from __future__ import annotations

import abc
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from enum import Enum
from typing import ClassVar, Protocol, runtime_checkable

from importdoctor.domain.models.dataset import Dataset, DatasetChunk
from importdoctor.domain.models.health import Dimension
from importdoctor.domain.models.issue import CellRef, Issue, Severity
from importdoctor.domain.types import CellValue


class RuleScope(Enum):
    """How a rule reads the dataset (its category); drives the engine's execution plan."""

    CELL = "cell"
    COLUMN = "column"
    ROW = "row"
    CROSS_ROW = "cross_row"
    DATASET = "dataset"


class FixKind(Enum):
    """The kind of change a fixer makes; surfaced to the diff viewer for color-coding."""

    NORMALIZE = "normalize"
    REFORMAT = "reformat"
    FILL = "fill"
    REPLACE = "replace"
    DROP_ROW = "drop_row"
    DEDUPLICATE = "deduplicate"
    CUSTOM = "custom"


@dataclass(frozen=True, slots=True)
class ParamSpec:
    """A typed declaration of one rule parameter (for config + UI)."""

    type: type
    default: object
    minimum: float | None = None
    maximum: float | None = None
    choices: tuple[object, ...] | None = None
    label: str = ""
    help: str = ""


@dataclass(frozen=True, slots=True)
class RuleMetadata:
    """Declarative metadata describing a rule (used by the planner, UI, and catalog)."""

    rule_id: str
    title: str
    category: RuleScope
    dimension: Dimension
    default_severity: Severity
    description: str
    param_schema: Mapping[str, ParamSpec] = field(default_factory=dict)
    has_fixer: bool = False
    depends_on: tuple[str, ...] = ()
    default_enabled: bool = True
    plugin_id: str | None = None


@dataclass(frozen=True, slots=True)
class CellUnit:
    """A single cell of work for a CELL-scoped rule."""

    row: int
    column: str
    value: CellValue


@dataclass(frozen=True, slots=True)
class RowUnit:
    """A whole row of work for a ROW-scoped rule (column-name -> value)."""

    row: int
    values: Mapping[str, CellValue]


@dataclass(frozen=True, slots=True)
class ColumnUnit:
    """One column's slice of the current chunk, for a COLUMN-scoped rule.

    ``start_row`` is the dataset row index of ``values[0]``, so a rule can report absolute
    locations while still seeing only a chunk at a time.
    """

    column: str
    values: Sequence[CellValue]
    start_row: int


type WorkUnit = CellUnit | RowUnit | ColumnUnit


@dataclass(frozen=True, slots=True)
class RuleContext:
    """Read-only context passed to a rule during evaluation."""

    dataset: Dataset
    params: Mapping[str, object] = field(default_factory=dict)
    column_index: int | None = None


@dataclass(frozen=True, slots=True)
class Fix:
    """A single proposed, reversible change to one cell (a pure proposal)."""

    rule_id: str
    location: CellRef
    old_value: CellValue
    new_value: CellValue
    label: str
    confidence: float = 1.0


@runtime_checkable
class Rule(Protocol):
    """A stateless, deterministic detector that yields :class:`Issue`s.

    Paired to a :class:`Fixer` by ``rule_id``. Must not mutate the dataset. ``rule_id`` and
    ``metadata`` are read-only (satisfied by a property or a ClassVar on implementations).
    """

    @property
    def rule_id(self) -> str: ...

    @property
    def metadata(self) -> RuleMetadata: ...

    def applies_to(self, ctx: RuleContext) -> bool: ...

    def targets_column(self, column: str, ctx: RuleContext) -> bool:
        """Whether this rule can ever report against ``column``.

        The engine asks once per column per chunk and skips every cell of a column a rule
        declines, so a rule that only looks at one column costs nothing on the other forty.
        Answering conservatively (``True``) is always safe.
        """
        ...

    def evaluate(self, unit: WorkUnit, ctx: RuleContext) -> Iterator[Issue]: ...


@runtime_checkable
class Fixer(Protocol):
    """A pure repairer paired to a :class:`Rule` by ``rule_id``.

    ``propose``/``propose_bulk`` read the dataset and return :class:`Fix` proposals; they
    never mutate it (mutation happens later via the staging layer / fix commands).
    """

    rule_id: str
    kind: FixKind

    def can_fix(self, issue: Issue, dataset: Dataset) -> bool: ...

    def propose(self, issue: Issue, dataset: Dataset) -> Fix | None: ...

    def propose_bulk(self, issues: Sequence[Issue], dataset: Dataset) -> Iterable[Fix]: ...


@runtime_checkable
class AccumulatingRule(Protocol):
    """A rule that must see the whole dataset before it can report anything.

    Cross-row, dataset-wide, and full-pass column rules cannot decide from a single chunk: a
    value is only a duplicate once a later row repeats it. The rule itself stays **stateless**
    like every other rule — the engine owns the state object the rule creates, feeds each chunk
    to :meth:`observe`, and asks for issues once at the end. Keeping state outside the rule is
    what lets the same rule instance be shared across concurrent runs.

    See ``docs/03-engine/01-rule-engine.md`` §6 (finalize phase).
    """

    @property
    def rule_id(self) -> str: ...

    @property
    def metadata(self) -> RuleMetadata: ...

    def applies_to(self, ctx: RuleContext) -> bool: ...

    def new_state(self) -> object:
        """Create this rule's private accumulator for one validation run."""
        ...

    def observe(self, chunk: DatasetChunk, state: object, ctx: RuleContext) -> None:
        """Fold one chunk into ``state``. Must not emit issues or mutate the dataset."""
        ...

    def finalize(self, state: object, ctx: RuleContext) -> Iterator[Issue]:
        """Emit issues from the accumulated ``state``, in a deterministic order."""
        ...


#: Either kind of rule. The registry holds both; the planner routes by scope.
type AnyRule = Rule | AccumulatingRule


class BaseAccumulatingRule(abc.ABC):
    """Convenience base for finalize-phase rules; derives ``rule_id`` from ``metadata``."""

    metadata: ClassVar[RuleMetadata]

    @property
    def rule_id(self) -> str:
        return self.metadata.rule_id

    def applies_to(self, ctx: RuleContext) -> bool:
        return True

    @abc.abstractmethod
    def new_state(self) -> object: ...

    @abc.abstractmethod
    def observe(self, chunk: DatasetChunk, state: object, ctx: RuleContext) -> None: ...

    @abc.abstractmethod
    def finalize(self, state: object, ctx: RuleContext) -> Iterator[Issue]: ...


class BaseRule(abc.ABC):
    """Convenience base for rules: derives ``rule_id`` from ``metadata``."""

    metadata: ClassVar[RuleMetadata]

    @property
    def rule_id(self) -> str:
        return self.metadata.rule_id

    def applies_to(self, ctx: RuleContext) -> bool:
        return True

    def targets_column(self, column: str, ctx: RuleContext) -> bool:
        """Default: a rule is assumed to look at every column until it says otherwise."""
        return True

    @abc.abstractmethod
    def evaluate(self, unit: WorkUnit, ctx: RuleContext) -> Iterator[Issue]: ...


class BaseFixer(abc.ABC):
    """Convenience base for fixers: ``propose_bulk`` maps ``propose`` by default."""

    rule_id: ClassVar[str]
    kind: ClassVar[FixKind]

    def can_fix(self, issue: Issue, dataset: Dataset) -> bool:
        return True

    @abc.abstractmethod
    def propose(self, issue: Issue, dataset: Dataset) -> Fix | None: ...

    def propose_bulk(self, issues: Sequence[Issue], dataset: Dataset) -> Iterable[Fix]:
        for issue in issues:
            fix = self.propose(issue, dataset)
            if fix is not None:
                yield fix


# --- Built-in registration collector --------------------------------------------------
# Import-time self-registration per the engine docs. The composition root reads these via
# iter_builtin_rules()/iter_builtin_fixers() and populates the injected RuleRegistry.

_BUILTIN_RULES: list[AnyRule] = []
_BUILTIN_FIXERS: list[Fixer] = []


class _Register:
    """Decorator namespace for built-in self-registration (``@register.rule`` / ``.fixer``)."""

    def rule[T: type](self, cls: T) -> T:
        _BUILTIN_RULES.append(cls())
        return cls

    def fixer[T: type](self, cls: T) -> T:
        _BUILTIN_FIXERS.append(cls())
        return cls


register = _Register()


def iter_builtin_rules() -> tuple[AnyRule, ...]:
    """All rules registered via ``@register.rule`` at import time."""
    return tuple(_BUILTIN_RULES)


def iter_builtin_fixers() -> tuple[Fixer, ...]:
    """All fixers registered via ``@register.fixer`` at import time."""
    return tuple(_BUILTIN_FIXERS)
