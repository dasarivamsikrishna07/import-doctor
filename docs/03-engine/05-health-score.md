# Health Score

**Document:** 03-engine/05-health-score.md
**Status:** Draft v1.0
**Last updated:** 2026-06-28
**Related:** ../03-engine/01-rule-engine.md, ../03-engine/02-validation-rules-catalog.md, ../03-engine/04-schema-validation.md, ../03-engine/06-fix-engine.md, ../03-engine/07-undo-redo.md, ../02-architecture/03-application-services.md, ../05-ui-ux/03-screens-and-layouts.md

## Purpose

The Health Score condenses all validation results into a single, explainable **0–100** number
plus a per-dimension breakdown, so a non-technical user instantly knows how clean a dataset is.
It is computed deterministically from rule outcomes, weighted by how many rows each issue
affects and by configurable dimension weights, and it recomputes live as fixes are applied.

---

## Table of Contents

1. [The six dimensions](#1-the-six-dimensions)
2. [Per-rule scoring](#2-per-rule-scoring)
3. [Aggregation formula](#3-aggregation-formula)
4. [Worked example (with numbers)](#4-worked-example-with-numbers)
5. [Data model](#5-data-model)
6. [Service signature](#6-service-signature)
7. [Per-dimension breakdown and drill-down](#7-per-dimension-breakdown-and-drill-down)
8. [Recomputation on fixes](#8-recomputation-on-fixes)
9. [Trend / history](#9-trend--history)
10. [Configuration of weights](#10-configuration-of-weights)
11. [Edge cases](#11-edge-cases)
12. [Open questions / Future](#12-open-questions--future)

---

## 1. The six dimensions

Every rule declares the data-quality **dimension** it measures. The score rolls up per
dimension, then into an overall figure.

| Dimension | Question it answers | Example rules |
|-----------|---------------------|---------------|
| **Completeness** | Are required values present? | missing required field, empty cell |
| **Validity** | Do values conform to type/format/constraint? | bad date, regex mismatch, out-of-range |
| **Uniqueness** | Are values that must be distinct, distinct? | duplicate key, duplicate email |
| **Consistency** | Do related values agree across the dataset? | mixed units, conflicting state/zip |
| **Accuracy** | Do values match a reference/allowed set? | enum/lookup mismatch, checksum fail |
| **Timeliness** | Are date/time values current/in-range? | future hire-date, stale timestamp |

`Timeliness` is optional: if no rule maps to it, it is omitted from the breakdown and its weight
redistributed (§3, §11).

---

## 2. Per-rule scoring

Each executed rule yields a `RuleResult` with an **outcome** and an **affected-row ratio**.

Outcome score:

| Outcome | `s_rule` |
|---------|----------|
| Passed | **1.0** |
| Warning | **0.5** |
| Failed | **0.0** |

A rule's *failure intensity* is scaled by how much of the data it touches. For a rule `r`:

```
affected_ratio_r = affected_rows_r / evaluated_rows_r        # in [0, 1]
```

The per-rule contribution is computed so that a problem affecting few rows barely dents the
score, while a pervasive problem hurts:

```
score_r = 1 - (1 - s_outcome_r) * affected_ratio_r
```

- Passed (`s_outcome = 1`) ⇒ `score_r = 1` regardless of ratio.
- Failed (`s_outcome = 0`) ⇒ `score_r = 1 - affected_ratio_r`.
- Warning (`s_outcome = 0.5`) ⇒ `score_r = 1 - 0.5 * affected_ratio_r`.

Each rule also carries an optional **rule weight** `w_r` (default 1.0) for relative importance
within its dimension (e.g. a primary-key duplicate matters more than a cosmetic warning).

---

## 3. Aggregation formula

**Step 1 — Dimension score** (weighted mean of its rules' scores), as a percentage:

```
                 Σ_r∈D ( w_r * score_r )
   Dim(D) = 100 * ───────────────────────
                       Σ_r∈D ( w_r )
```

A dimension with no executed rules is *N/A* and excluded.

**Step 2 — Overall score** (weighted mean of present dimensions):

```
              Σ_D ( W_D * Dim(D) )
   Overall = ─────────────────────          # W_D = configurable dimension weight
                  Σ_D ( W_D )
```

Only **present** dimensions contribute, so absent dimensions (e.g. Timeliness with no rule)
do not penalize the score — their weight drops out of both numerator and denominator
(effective re-normalization).

Default dimension weights `W_D`:

| Dimension | Default `W_D` |
|-----------|---------------|
| Completeness | 1.5 |
| Validity | 1.5 |
| Uniqueness | 1.0 |
| Consistency | 1.0 |
| Accuracy | 1.0 |
| Timeliness | 0.5 |

The final score is rounded to an integer for display; the unrounded value and band are kept.

Score bands (for the gauge color; colorblind-safe palette per
../05-ui-ux/02-design-system-and-theming.md):

| Band | Range | Meaning |
|------|-------|---------|
| Good | 90–100 | Export-ready |
| Fair | 70–89 | Minor issues |
| Poor | 40–69 | Significant issues |
| Critical | 0–39 | Major remediation needed |

**An unresolved ERROR caps the band at Fair.** The score averages over rules, so a handful of severe hits among fifty passing rules still lands in the 90s: a five-row invoice file containing the impossible date `2026-02-30` scored 98 and was labelled *Export-ready*. An ERROR means the value blocks the import it is being prepared for, so claiming export-readiness alongside one is simply false. While `failures > 0` the band is therefore never `Good`, whatever the arithmetic says.

The **number is not adjusted** — only the band is capped. The score answers "how much of this data is clean?" and 98 is an honest answer to that; the band answers "can I ship it?" and that answer is no. Callers that need the raw figure keep it.

---

## 4. Worked example (with numbers)

Dataset: **1,000 rows**. Rules executed (all `w_r = 1.0` except noted):

| Rule | Dimension | Outcome | affected / evaluated | ratio | `score_r` |
|------|-----------|---------|----------------------|-------|-----------|
| required.email | Completeness | Failed | 50 / 1000 | 0.050 | 1 − 1·0.050 = **0.950** |
| required.name | Completeness | Passed | 0 / 1000 | 0.000 | **1.000** |
| date.format | Validity | Failed | 120 / 1000 | 0.120 | 1 − 1·0.120 = **0.880** |
| number.range | Validity | Warning | 30 / 1000 | 0.030 | 1 − 0.5·0.030 = **0.985** |
| unique.email (w=2.0) | Uniqueness | Failed | 80 / 1000 | 0.080 | 1 − 1·0.080 = **0.920** |
| enum.country | Accuracy | Failed | 10 / 1000 | 0.010 | 1 − 1·0.010 = **0.990** |
| consistency.state_zip | Consistency | Passed | 0 / 1000 | 0.000 | **1.000** |

(No rule maps to Timeliness in this run ⇒ Timeliness is N/A and excluded.)

**Dimension scores:**

```
Completeness = 100 * (1*0.950 + 1*1.000) / (1+1)         = 100 * 1.950/2   = 97.50
Validity     = 100 * (1*0.880 + 1*0.985) / (1+1)         = 100 * 1.865/2   = 93.25
Uniqueness   = 100 * (2*0.920) / 2                        = 100 * 1.840/2   = 92.00
Accuracy     = 100 * (1*0.990) / 1                        = 99.00
Consistency  = 100 * (1*1.000) / 1                        = 100.00
Timeliness   = N/A (excluded)
```

**Overall** (defaults: Completeness 1.5, Validity 1.5, Uniqueness 1.0, Consistency 1.0,
Accuracy 1.0; Timeliness excluded ⇒ ΣW = 6.0):

```
numerator = 1.5*97.50 + 1.5*93.25 + 1.0*92.00 + 1.0*100.00 + 1.0*99.00
          = 146.250  + 139.875   + 92.000     + 100.000    + 99.000
          = 577.125
Overall   = 577.125 / 6.0 = 96.19  →  display 96  (band: Fair)
```

The arithmetic lands in the Good range, but this example carries ERROR-severity failures
(`required.email`, `date.format`, `unique.email`, `enum.country`), so the band is capped at Fair
per §3. Resolve those and the same 96 reports as Good.

After bulk-fixing `date.format` to 0 affected (all repaired), Validity recomputes:

```
date.format  score_r = 1.000  (Passed)
Validity     = 100 * (1.000 + 0.985)/2 = 99.25
numerator    = 1.5*97.50 + 1.5*99.25 + 92.00 + 100.00 + 99.00 = 596.125
Overall      = 596.125 / 6.0 = 99.35  →  display 99
```

The +3 jump is shown as a live delta when the fix is applied (§8).

---

## 5. Data model

```python
# domain/model.py  (HealthScore is a canonical domain type)

class Dimension(enum.Enum):
    COMPLETENESS = "completeness"
    VALIDITY     = "validity"
    UNIQUENESS   = "uniqueness"
    CONSISTENCY  = "consistency"
    ACCURACY     = "accuracy"
    TIMELINESS   = "timeliness"

@dataclass(frozen=True)
class RuleScore:
    rule_id: str
    dimension: Dimension
    outcome: Outcome              # PASSED / WARNING / FAILED
    affected_rows: int
    evaluated_rows: int
    rule_weight: float            # w_r
    score: float                  # score_r in [0,1]
    issue_count: int              # for drill-down

@dataclass(frozen=True)
class DimensionScore:
    dimension: Dimension
    value: float | None           # 0..100, or None if N/A
    weight: float                 # W_D
    rules: tuple[RuleScore, ...]

@dataclass(frozen=True)
class HealthScore:
    overall: float                # 0..100 (unrounded)
    band: Band                    # GOOD / FAIR / POOR / CRITICAL
    dimensions: tuple[DimensionScore, ...]
    total_rows: int
    total_issues: int
    computed_at: float            # epoch seconds
    config_hash: str              # weights/version used (for trend comparability)
```

---

## 6. Service signature

```python
# application/health_service.py

class HealthService:
    def __init__(self, config: ConfigStore, bus: SignalBus): ...

    def compute(
        self,
        rule_results: Sequence[RuleResult],
        evaluated_rows: int,
        weights: DimensionWeights | None = None,   # None => config defaults
    ) -> HealthScore:
        """Pure, deterministic aggregation of rule results into a HealthScore."""

    def recompute_after_fix(self, session: Session) -> HealthScore:
        """Re-aggregate from the latest (post-fix) rule results; emits healthChanged."""

    def history(self, session: Session) -> Sequence[HealthSnapshot]:
        """Ordered snapshots for the trend chart."""
```

`compute()` lives in the application layer and depends only on domain types; it contains **no
Qt/pandas/I/O**, so it is unit-testable with fake results (../07-quality/01-testing-strategy.md).

---

## 7. Per-dimension breakdown and drill-down

The Health panel (../05-ui-ux/03-screens-and-layouts.md) shows:

```
 Overall Health   ████████████████████░  96  (Good)

 Completeness  97  ████████████████████░   2 issues
 Validity      93  ███████████████████░░   2 issues
 Uniqueness    92  ███████████████████░░   1 issue
 Consistency  100  █████████████████████   0 issues
 Accuracy      99  ████████████████████░   1 issue
 Timeliness   N/A  (no rules)
```

Drill-down path: **Overall → Dimension → Rule → Issues**. Clicking a dimension expands its
`RuleScore`s; clicking a rule filters the Issues panel to that `rule_id`, which in turn locates
the offending cells in the grid. Each level exposes a one-click bulk-fix when a paired fixer
exists (../03-engine/06-fix-engine.md §6). `RuleScore.issue_count` and `affected_rows` are shown
to explain *why* a dimension is low.

---

## 8. Recomputation on fixes

- The score is recomputed whenever the committed state changes: after **Apply**, **undo**, or
  **redo** (`_after_mutation` in ../03-engine/07-undo-redo.md calls `recompute_after_fix`).
- **Incremental recompute (default):** fixing issues of rule `r` only re-evaluates rule `r`
  (and any rules whose inputs changed), updates that `RuleScore`, and re-aggregates — cheap,
  since aggregation is O(#rules).
- **Full recompute:** triggered on schema change, profile change, or weight change.
- The UI animates the delta (e.g. `96 → 99 (+3)`) and updates the dimension bars. A live
  preview can show the *projected* score for a staged-but-uncommitted fix before Apply.

---

## 9. Trend / history

```python
@dataclass(frozen=True)
class HealthSnapshot:
    overall: float
    band: Band
    dimensions: dict[Dimension, float | None]
    at: float                      # epoch seconds
    cause: str                     # "initial" | "fix:<rule_id>" | "undo" | "schema"
```

- A snapshot is appended after each committed mutation (deduped if unchanged), stored in the
  `Session` (../02-architecture/09-session-management.md) and persisted with it.
- A sparkline/trend chart shows the score climbing as the user cleans data; hovering a point
  shows the `cause` and dimension values.
- Snapshots record `config_hash`; if weights changed mid-session, the trend marks the boundary
  so points remain interpretable.

---

## 10. Configuration of weights

```python
@dataclass(frozen=True)
class DimensionWeights:
    completeness: float = 1.5
    validity: float = 1.5
    uniqueness: float = 1.0
    consistency: float = 1.0
    accuracy: float = 1.0
    timeliness: float = 0.5
```

- Stored via the `ConfigStore` port (../02-architecture/10-configuration.md), key prefix
  `health.weights.*`, plus `health.fix_all_threshold` is unrelated (lives in fix config).
- Weights are editable per **profile** (../03-engine/01-rule-engine.md) so different teams can
  emphasize different dimensions (e.g. finance weights Validity/Accuracy higher).
- Rule weights `w_r` and the outcome thresholds that decide Passed/Warning/Failed are declared
  by each rule and overridable per profile.
- Changing any weight triggers a full recompute and a trend boundary marker; weights are
  validated (non-negative, not all zero).

---

## 11. Edge cases

| Case | Behavior |
|------|----------|
| Empty dataset (0 rows) | All ratios undefined; rules report N/A; overall shown as `N/A` (not 0). |
| Dimension with no rules | Excluded from breakdown; weight dropped from denominator. |
| All weights zero | Rejected at config validation; falls back to defaults. |
| Rule errored (not run) | Excluded from scoring; surfaced as an engine warning, not a data failure. |
| `affected_rows > evaluated_rows` | Clamped to ratio ≤ 1.0; logged as a rule bug. |
| Cross-row rule (duplicates) | `affected_rows` = rows in duplicate groups; `evaluated_rows` = full dataset. |
| Sampling/streaming partial validation | `evaluated_rows` reflects rows actually checked; score marked "provisional" until full pass completes. |

---

## 12. Open questions / Future

> **✅ DECISION (2026-06-28): this richer model is canonical.** The conflict with the leaner
> shape in [../02-architecture/02-domain-model.md](../02-architecture/02-domain-model.md) §13
> is resolved in favor of this document: `HealthScore` carries `band`, `DimensionScore`,
> totals, `computed_at`, and `config_hash`; per-rule scoring uses an explicit `Outcome`; and
> aggregation lives in `application/health_service.py`. `RuleResult` gains
> `dimension` / `evaluated_rows` / `rule_weight`.
>
> **Migration status:** the domain core currently ships the interim lean shape. The richer
> domain types (`Outcome`, `Band`, `RuleScore`, `DimensionScore`, extended `RuleResult`,
> richer `HealthScore`) and the `application/health_service.py` aggregation are scheduled to
> be implemented together as the **Health module**, at which point doc-02 §13 will be updated
> to match. Nothing depends on the interim types yet.


- **Column-level health** (a mini score per column) for wide datasets.
- **Severity-weighted outcomes** beyond the 1/0.5/0 mapping (e.g. ERROR vs WARNING severity
  feeding the outcome).
- **Target/SLA thresholds** per dimension with pass/fail gating for export.
- **Comparative health** across two file versions or against a baseline schema.
- **Confidence interval** on provisional (sampled) scores during very large streaming loads.
