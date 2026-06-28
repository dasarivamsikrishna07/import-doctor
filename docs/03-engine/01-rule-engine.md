# Rule Engine

**Document:** 03-engine/01-rule-engine.md
**Status:** Draft v1.0
**Last updated:** 2026-06-28
**Related:** [Validation Rules Catalog](02-validation-rules-catalog.md), [Duplicate Detection](03-duplicate-detection.md), [Schema Validation](04-schema-validation.md), [Health Score](05-health-score.md), [Fix Engine](06-fix-engine.md), [Plugin SDK](../04-plugins/02-plugin-sdk.md), [Domain Model](../02-architecture/02-domain-model.md), [Concurrency & Threading](../02-architecture/05-concurrency-and-threading.md)

## Purpose

The rule engine is the deterministic heart of Import Doctor. It takes a `Dataset`, plans which validation rules to run and how (per-chunk vs. full-pass), executes them while streaming `Issue` batches to the UI, and guarantees that the same input always yields the same issues. This document specifies the `Rule` port, rule categories, the execution planner, configuration, registration, and custom-rule authoring. It deliberately contains contracts and pseudocode only — no full application code.

## Table of Contents

1. [Design Goals](#1-design-goals)
2. [The Rule Port](#2-the-rule-port)
3. [Rule Categories](#3-rule-categories)
4. [Rule Metadata & Registration](#4-rule-metadata--registration)
5. [The RuleRegistry](#5-the-ruleregistry)
6. [Execution Planner](#6-execution-planner)
7. [Rule Configuration & Parameters](#7-rule-configuration--parameters)
8. [Enabling/Disabling per Session & Profile](#8-enablingdisabling-per-session--profile)
9. [Rule Ordering & Dependencies](#9-rule-ordering--dependencies)
10. [Issue Production & Streaming](#10-issue-production--streaming)
11. [Determinism Guarantees](#11-determinism-guarantees)
12. [Custom Rule Authoring](#12-custom-rule-authoring)
13. [Failure Modes & Edge Cases](#13-failure-modes--edge-cases)
14. [Open Questions / Future](#14-open-questions--future)

---

## 1. Design Goals

- **Deterministic** — same input + same configuration ⇒ identical, identically-ordered issues (ADR-001, no AI in core).
- **Streaming** — issues surface incrementally in batches; first issues visible < 2s even on million-row files.
- **Independent, declarative rules** — each rule is a self-contained object; rules never call each other directly.
- **Memory-bounded** — most rules run per chunk so the full dataset need not be resident.
- **Pure domain** — the `Rule` port and all built-in rules live in `domain/` and import nothing heavy (no Qt, no pandas, no I/O).
- **Pairable with fixers** — a `Rule` and its `Fixer` share a `rule_id`, enabling auto/bulk fix (see [Fix Engine](06-fix-engine.md)).
- **Extensible** — third parties add rules via the Plugin SDK without touching core.

---

## 2. The Rule Port

A `Rule` is a stateless detector. The engine calls it with a unit of work appropriate to its category and collects the `Issue`s it yields. Rules MUST NOT mutate the `Dataset` — detection and repair are strictly separated (repair belongs to `Fixer`).

```python
# domain/ports.py  (illustrative signature — not implementation)

from typing import Protocol, Iterable, Iterator, Mapping, Any

class RuleContext(Protocol):
    """Read-only view passed to a rule during execution."""
    dataset: "Dataset"
    params: Mapping[str, Any]          # resolved parameters for this rule
    column_index: int | None           # set for column/cell-scoped invocations
    chunk_offset: int                   # absolute row index of chunk row 0
    cancel: "CancelToken"              # cooperative cancellation, checked between units

class Rule(Protocol):
    rule_id: str                       # stable id, e.g. "whitespace.trim"
    metadata: "RuleMetadata"

    def applies_to(self, ctx: RuleContext) -> bool:
        """Cheap predicate: should this rule run given column type/params?"""

    def evaluate(self, unit: "WorkUnit", ctx: RuleContext) -> Iterator["Issue"]:
        """Yield zero or more Issues for the given work unit.
        MUST be pure & side-effect free. MUST be deterministic."""
```

`WorkUnit` is one of: a `Cell`, a `Column` (or column chunk), a `Row`, a `Chunk` (block of rows), or the whole `Dataset` (full-pass). The planner (§6) decides which `WorkUnit` flavor a rule receives based on its category.

An `Issue` (see [Domain Model](../02-architecture/02-domain-model.md)) carries:

| Field | Meaning |
|-------|---------|
| `rule_id` | Producing rule; links to the paired fixer. |
| `severity` | `ERROR` / `WARNING` / `INFO` (rule default, overridable by config). |
| `message` | Plain-language description for end users. |
| `location` | `(row, column)` / column / dataset scope. |
| `suggested_fix` | Optional preview of the repair the paired fixer would apply. |

---

## 3. Rule Categories

The category determines what `WorkUnit` the planner feeds the rule and when it can run.

| Category | Work unit | Runs per-chunk? | Examples |
|----------|-----------|-----------------|----------|
| **Cell-level** | single cell | Yes | trim whitespace, non-printable chars, date format, number cleanup |
| **Column-level** | one column (streamed in chunks, may need aggregation) | Per-chunk for detection; some need full pass for column-wide stats | type consistency, leading-zero preservation, casing normalization |
| **Row-level** | one row (all cells) | Yes | column-count mismatch, required-field-by-row, cross-field consistency within a row |
| **Cross-row** | multiple rows / whole column key space | No — needs accumulation | uniqueness, duplicate rows/keys, referential consistency |
| **Dataset-level** | entire dataset / schema | No — full pass | header/column-count mismatch, schema validation, outlier detection on a distribution |

> Cell-, column- (detection phase), and row-level rules are *streamable*: they run as each chunk arrives. Cross-row and dataset-level rules are *accumulating*: they build state across chunks and emit issues at finalize time.

---

## 4. Rule Metadata & Registration

Every rule carries declarative metadata used by the planner, the configuration UI, and the catalog generator.

```python
@dataclass(frozen=True)
class RuleMetadata:
    rule_id: str
    title: str                          # human title for UI
    category: RuleCategory              # CELL | COLUMN | ROW | CROSS_ROW | DATASET
    dimension: QualityDimension         # COMPLETENESS | VALIDITY | UNIQUENESS |
                                        # CONSISTENCY | ACCURACY | TIMELINESS
    default_severity: Severity
    description: str                    # plain language
    param_schema: Mapping[str, ParamSpec]   # name -> type/default/range/enum
    has_fixer: bool                     # is a paired Fixer registered for rule_id?
    depends_on: tuple[str, ...] = ()    # rule_ids that must run earlier
    default_enabled: bool = True
    plugin_id: str | None = None        # None for built-ins
```

Built-in rules self-register at import time via a decorator:

```python
@register(group="rules")
class TrimWhitespaceRule:
    rule_id = "whitespace.trim"
    metadata = RuleMetadata(
        rule_id="whitespace.trim",
        title="Leading/Trailing Whitespace",
        category=RuleCategory.CELL,
        dimension=QualityDimension.CONSISTENCY,
        default_severity=Severity.WARNING,
        description="Detects cells with leading or trailing whitespace.",
        param_schema={"trim_internal": ParamSpec(bool, default=False)},
        has_fixer=True,
    )
    def applies_to(self, ctx): return True
    def evaluate(self, unit, ctx):
        value = unit.value
        if value is not None and value != value.strip():
            yield Issue(
                rule_id=self.rule_id,
                severity=ctx.params.get("severity", self.metadata.default_severity),
                message="Value has leading or trailing spaces.",
                location=Location(row=unit.row, column=unit.column),
                suggested_fix=value.strip(),
            )
```

The `@register` decorator records the class into the process-wide `RuleRegistry` keyed by `rule_id`. The corresponding `Fixer` registers under the same `rule_id` into the fixer registry (see [Fix Engine](06-fix-engine.md)). Plugin rules register through the same decorator but are discovered via `importlib.metadata.entry_points(group="importdoctor.rules")` (see [Plugin SDK](../04-plugins/02-plugin-sdk.md)).

---

## 5. The RuleRegistry

`RuleRegistry` is a domain port; its default in-process implementation lives in `infrastructure/`. It is the single lookup surface for rules and their metadata.

```python
class RuleRegistry(Protocol):
    def register(self, rule: Rule) -> None: ...
    def get(self, rule_id: str) -> Rule: ...
    def all(self) -> list[Rule]: ...
    def by_category(self, cat: RuleCategory) -> list[Rule]: ...
    def by_dimension(self, dim: QualityDimension) -> list[Rule]: ...
    def metadata(self, rule_id: str) -> RuleMetadata: ...
    def fixer_for(self, rule_id: str) -> "Fixer | None": ...
```

Registration rules:

- `rule_id` MUST be globally unique. Duplicate registration raises `PluginError` (built-ins win conflicts; a plugin cannot shadow a built-in `rule_id`).
- Registry is populated once at composition root (`main.py`): import built-ins, then load enabled plugins.
- Iteration order is **stable and sorted by `rule_id`** to support determinism (§11).

---

## 6. Execution Planner

The planner turns the registered+enabled rule set into an ordered **execution plan** with two phases.

```
                ┌────────────────────────────────────────────┐
                │             ExecutionPlanner                │
                │  input: enabled rules, schema, config       │
                │  output: ExecutionPlan                      │
                └────────────────────────────────────────────┘
                                   │
            ┌──────────────────────┴───────────────────────┐
            ▼                                               ▼
   STREAMING PHASE (per chunk)                     FINALIZE PHASE (after last chunk)
   - cell-level rules                              - cross-row rules (dup/unique)
   - row-level rules                               - dataset-level rules
   - column-level detection                        - column rules needing full stats
   - accumulators update state                     - schema cross-checks
```

**Plan construction algorithm (pseudocode):**

```
def build_plan(enabled_rules, schema, config):
    streaming, finalize = [], []
    for rule in topologically_sort(enabled_rules):     # respects depends_on
        cat = rule.metadata.category
        if cat in (CELL, ROW) or (cat == COLUMN and rule.is_streamable()):
            streaming.append(rule)
        else:
            finalize.append(rule)                       # CROSS_ROW, DATASET, full-pass COLUMN
    return ExecutionPlan(streaming=streaming, finalize=finalize)
```

**Execution loop (runs on a `QThread` worker — see [Concurrency](../02-architecture/05-concurrency-and-threading.md)):**

```
def run(plan, dataset, sink, cancel):
    batch = IssueBatcher(flush_size=BATCH_SIZE, flush_ms=FLUSH_INTERVAL)
    accumulators = init_accumulators(plan.finalize)
    for chunk in dataset.chunks(CHUNK_SIZE):
        cancel.check()                                   # cooperative cancel between chunks
        for rule in plan.streaming:
            for unit in iter_units(rule, chunk):
                for issue in rule.evaluate(unit, ctx):
                    batch.add(issue)
        feed_accumulators(accumulators, chunk)           # cross-row state
        sink.emit(batch.drain_if_due())                  # progress(int) + issuesBatch(list)
    for rule in plan.finalize:
        for issue in rule.finalize(accumulators):
            batch.add(issue)
    sink.emit(batch.drain_all())
```

The planner also performs **rule pruning**: a rule whose `applies_to(ctx)` is false for every target column (e.g. a date rule on a column the schema types as integer) is dropped from the plan, saving work.

---

## 7. Rule Configuration & Parameters

Each rule declares a `param_schema` (typed, with defaults, ranges, and enums). At runtime, parameters are resolved in precedence order (highest wins):

1. Per-session override (UI-adjusted for this dataset).
2. Active profile (saved rule set — see §8).
3. Schema-derived constraint (e.g. an enum rule's allowed values come from the schema).
4. Rule default (`param_schema` default).

```python
@dataclass(frozen=True)
class ParamSpec:
    type: type                  # bool | int | float | str | list | enum
    default: Any
    min: Any | None = None
    max: Any | None = None
    choices: tuple[Any, ...] | None = None
    label: str = ""             # UI label
    help: str = ""
```

`severity` is an implicit, always-present parameter on every rule, letting users promote/demote a rule's severity without code changes. Invalid parameter values are rejected at profile-load with a typed `ValidationError`, surfaced as a plain-language dialog.

---

## 8. Enabling/Disabling per Session & Profile

A **profile** is a saved, named set of `{enabled rules, parameter overrides, severity overrides, active schema reference}`. Profiles map directly onto import use cases (e.g. "Payroll CSV", "SAP vendor master"). They are persisted via the `ConfigStore` / `SessionStore` ports as JSON.

```python
@dataclass
class RuleProfile:
    profile_id: str
    name: str
    enabled_rule_ids: set[str]
    params: dict[str, dict[str, Any]]      # rule_id -> {param: value}
    schema_id: str | None
    version: int
```

- A **session** starts from a profile (or the built-in "Default" profile) and may carry ad-hoc overrides that are not saved unless the user promotes them to a profile.
- Disabling a rule removes it from the plan entirely (no work, no issues).
- Disabling a rule does not delete already-emitted issues retroactively within a finished run; re-running re-plans.
- The set of enabled plugins also gates which plugin rules are eligible.

---

## 9. Rule Ordering & Dependencies

Rules are independent, but some are most useful after normalization. `depends_on` declares ordering (e.g. an enum-validity rule may depend on `casing.normalize` detection running first so its messages reference normalized values). The planner topologically sorts on `depends_on`; cycles raise `ValidationError` at plan time.

Important constraints:

- Dependencies express **ordering only**, never data passing. Rules still receive only the `Dataset` (rules never mutate it during detection).
- Within a category and dependency tier, rules execute in **`rule_id` lexical order** — this is what makes issue ordering deterministic (§11).
- Fixing is a separate phase; detection ordering does not imply fix ordering (the Fix Engine has its own sequencing).

---

## 10. Issue Production & Streaming

Detection produces `Issue`s lazily (generators). The `IssueBatcher` buffers them and flushes a batch when either threshold is met:

- **Size threshold** — `BATCH_SIZE` issues accumulated (e.g. 200).
- **Time threshold** — `FLUSH_INTERVAL` elapsed (e.g. 100 ms).

Each flush emits the `issuesBatch(list[Issue])` Qt signal plus a `progress(int)` update. The UI model appends batches, so the issues table fills incrementally without blocking. Cancellation is checked between chunks; a cancelled run emits whatever has been batched and a `finished(cancelled=True)`.

Backpressure: if the UI cannot consume fast enough, the batcher coalesces; ordering within the run is preserved because batches are sequential.

The complete run yields a `RuleResult` summarizing counts per rule/dimension/severity, consumed by the [Health Score](05-health-score.md) engine.

---

## 11. Determinism Guarantees

Per ADR-001 the engine is fully deterministic. Guarantees:

1. **Stable rule order** — registry iteration sorted by `rule_id`; planner sorts within tiers lexically.
2. **Stable row/column traversal** — chunks are read in source order; `chunk_offset` yields absolute positions so issue `location`s are reproducible.
3. **No randomness, no wall-clock, no locale-dependent behavior** in detection. Any locale (e.g. date/number parsing) is taken from explicit config, never the host locale.
4. **No concurrency within a run** that affects ordering — chunk processing is sequential on one worker; cross-row accumulators are order-independent (commutative) or sort their output by key before emission.
5. **Batch boundaries do not affect content** — only the chunking of UI delivery, not which issues exist or their order.
6. **Stable tie-breaking** — when multiple issues share a location, they are ordered by `(rule_id, sub_index)`.

These guarantees enable golden-file regression testing (dirty input → exact expected issue list).

---

## 12. Custom Rule Authoring

Third parties (and internal teams) author rules against the versioned **Plugin SDK**, which re-exports the stable `Rule`, `RuleContext`, `RuleMetadata`, `Issue`, and `@register` interfaces. See [Plugin SDK](../04-plugins/02-plugin-sdk.md) for the full contract, manifest (`plugin.toml`), and lifecycle.

Authoring checklist:

1. Subclass / implement the `Rule` port; pick the narrowest viable category.
2. Choose a namespaced `rule_id` (`<plugin_id>.<name>`), which avoids collisions with built-ins.
3. Declare `RuleMetadata` (dimension, default severity, `param_schema`, `has_fixer`).
4. Keep `evaluate` pure and deterministic — no I/O, no globals, no randomness.
5. (Optional) Register a paired `Fixer` under the same `rule_id`.
6. Declare the rule in the plugin's `importdoctor.rules` entry point.

Minimal example (pseudocode):

```python
@register(group="rules")
class NoEmojiRule:
    rule_id = "acme.no_emoji"
    metadata = RuleMetadata(
        rule_id="acme.no_emoji",
        title="Disallow Emoji",
        category=RuleCategory.CELL,
        dimension=QualityDimension.VALIDITY,
        default_severity=Severity.INFO,
        description="Flags cells containing emoji characters.",
        param_schema={},
        has_fixer=True,
        plugin_id="acme",
    )
    def applies_to(self, ctx): return ctx.column_is_text
    def evaluate(self, unit, ctx):
        if unit.value and any(is_emoji(ch) for ch in unit.value):
            yield Issue(self.rule_id, self.metadata.default_severity,
                        "Cell contains emoji.", Location(unit.row, unit.column),
                        suggested_fix=strip_emoji(unit.value))
```

---

## 13. Failure Modes & Edge Cases

| Situation | Engine behavior |
|-----------|-----------------|
| A rule raises during `evaluate` | Caught per-unit; the rule is quarantined for the remainder of the run, an `INFO` engine issue is logged, other rules continue. One bad rule never aborts the run. |
| Plugin rule raises at load/init | Isolated per [Plugin Lifecycle](../04-plugins/03-plugin-lifecycle-and-security.md); plugin disabled, app continues. |
| Empty dataset / zero rows | Streaming phase no-ops; dataset-level rules still run (e.g. header checks). |
| Ragged rows (varying column count) | Row-level `structure.column_count` rule flags; cell rules clamp to available cells. |
| Cancellation mid-run | Stops between chunks, emits partial batches, `RuleResult` marked partial; not used for health score. |
| Duplicate `rule_id` at registration | `PluginError` at composition root; app refuses to wire the offending plugin. |
| Dependency cycle | `ValidationError` at plan build; surfaced as a config error dialog. |

---

## 14. Open Questions / Future

- **Incremental re-validation** — re-run only rules affected by a committed fix, rather than a full re-plan (perf optimization).
- **Rule cost model** — annotate rules with estimated cost so the planner can parallelize independent streaming rules across worker threads while preserving deterministic output ordering.
- **Sampling mode** — fast "first N rows" pre-scan to estimate issue density before a full run.
- **Cross-column rule groups** — first-class multi-column rule unit (currently modeled as row-level).
