# Duplicate Detection

**Document:** 03-engine/03-duplicate-detection.md
**Status:** Draft v1.0
**Last updated:** 2026-06-28
**Related:** [Rule Engine](01-rule-engine.md), [Validation Rules Catalog](02-validation-rules-catalog.md), [Schema Validation](04-schema-validation.md), [Fix Engine](06-fix-engine.md), [Health Score](05-health-score.md), [Large-File Streaming](../02-architecture/06-large-file-streaming.md), [Diff Viewer UI](../05-ui-ux/06-diff-viewer-ui.md)

## Purpose

Duplicate detection finds records that represent the same entity, both **exactly** (identical after normalization) and **fuzzily** (near-identical despite typos, casing, or spacing). This document specifies composite-key hashing, normalization, the blocking strategy that keeps fuzzy matching tractable at scale, the similarity algorithms and thresholds, the duplicate-group output model, performance characteristics, merge strategies (documented capability), UI hooks, and determinism. The engine is deterministic and offline (ADR-001).

## Table of Contents

1. [Overview & Two-Tier Approach](#1-overview--two-tier-approach)
2. [Normalization](#2-normalization)
3. [Exact Detection: Composite-Key Hashing](#3-exact-detection-composite-key-hashing)
4. [Fuzzy Detection](#4-fuzzy-detection)
5. [Blocking Strategy for Scale](#5-blocking-strategy-for-scale)
6. [Similarity Algorithms & Thresholds](#6-similarity-algorithms--thresholds)
7. [Duplicate-Group Output Model](#7-duplicate-group-output-model)
8. [Merge Strategies](#8-merge-strategies)
9. [Performance on Large Data](#9-performance-on-large-data)
10. [UI Hooks](#10-ui-hooks)
11. [Determinism](#11-determinism)
12. [Configuration Reference](#12-configuration-reference)
13. [Open Questions / Future](#13-open-questions--future)

---

## 1. Overview & Two-Tier Approach

Duplicate detection runs as **cross-row** rules in the engine's finalize phase (see [Rule Engine §6](01-rule-engine.md)) — it requires accumulating state across all rows and cannot complete per-chunk. Two tiers run, sharing one normalization pipeline:

| Tier | rule_id | Method | Output |
|------|---------|--------|--------|
| Exact | `uniqueness.duplicate_key`, `uniqueness.duplicate_row_exact`, `uniqueness.column_unique` | composite-key hashing | exact duplicate groups |
| Fuzzy | `uniqueness.fuzzy_duplicate` | blocking + similarity scoring | near-duplicate groups with confidence |

```
rows ──► normalize ──► [exact: hash buckets] ──► exact groups
                  └──► [blocking keys] ──► candidate pairs ──► similarity ──► fuzzy groups
```

Exact detection is cheap and runs always; fuzzy detection is opt-in per profile (it is more expensive and may surface false positives requiring review).

---

## 2. Normalization

Both tiers normalize the selected columns before comparison so trivial differences don't hide duplicates. Normalization is configurable and is applied **only for matching** — it never alters the staged data (the original values are preserved for display and merge).

Default normalization pipeline (each step toggleable):

1. Trim leading/trailing whitespace; collapse internal whitespace.
2. Unicode normalize to NFC; strip zero-width and control characters.
3. Casefold (Unicode-aware lowercasing).
4. Strip accents/diacritics (transliterate to ASCII) — optional, default on for fuzzy.
5. Remove configured punctuation (for fuzzy; default keeps for exact unless enabled).
6. Field-type-aware canonicalization: phone → digits only; email → lowercase + trim; dates → ISO; numbers → canonical numeric.

```python
@dataclass(frozen=True)
class NormalizationOptions:
    trim: bool = True
    collapse_ws: bool = True
    casefold: bool = True
    strip_accents: bool = True
    strip_punct: bool = False
    unicode_form: str = "NFC"
    type_aware: bool = True
```

---

## 3. Exact Detection: Composite-Key Hashing

A **composite key** is built from the user-selected key columns (or all columns for full-row dedup). Each selected cell is normalized, then the normalized values are joined with a non-collision separator and hashed.

```python
def composite_key(row, key_columns, opts) -> bytes:
    parts = [normalize(row[c], opts) for c in key_columns]
    payload = UNIT_SEP.join(parts)            # U+001F separator avoids collisions
    return blake2b(payload.encode("utf-8"), digest_size=16).digest()
```

- A streaming hash map accumulates `key_hash -> [row_indices]` as chunks arrive (so exact detection can update incrementally even though it emits at finalize).
- Any hash bucket with ≥ 2 rows is an **exact duplicate group**.
- `blake2b` is fast, deterministic, and collision-resistant for this purpose; the hash is keyed only to group rows, not for security.
- For very large key spaces, the hash map can spill to a disk-backed store (see [Large-File Streaming](../02-architecture/06-large-file-streaming.md)) keeping memory bounded.

Survivor selection for the group's representative is deterministic (lowest source row index by default; see §7).

---

## 4. Fuzzy Detection

Fuzzy detection finds groups that exact hashing misses (`"Jon Smith"` vs `"John Smith "`). Naive all-pairs comparison is O(n²) and infeasible at scale, so it proceeds in three stages:

```
1. Blocking      → partition rows into blocks likely to contain matches
2. Pair scoring  → compute similarity only within blocks
3. Clustering    → group rows whose pairwise similarity ≥ threshold
```

Only candidate pairs produced by blocking are scored. Clustering uses a union-find (disjoint-set) over pairs that meet the threshold, producing transitive groups. To keep groups meaningful, an optional `max_group_diameter` rejects chaining of dissimilar records.

---

## 5. Blocking Strategy for Scale

Blocking reduces the comparison space from O(n²) to roughly O(n · b) where b is average block size. A row may be assigned multiple blocking keys; rows sharing any blocking key become candidate pairs.

Supported blocking strategies (configurable, combinable):

| Strategy | Key derivation | Good for |
|----------|----------------|----------|
| Prefix | first k normalized characters of a column | typos after position k |
| Sorted-token | sort tokens, take first token / first letters | word-order differences |
| Phonetic | Soundex / Metaphone code of a name column | spelling variants of names |
| N-gram | shared character n-grams (e.g. trigrams) | scattered typos |
| Compound | concatenation of multiple column blocking keys | high-precision keys |
| Sorted-neighborhood | sort by a key, slide a window of size w | numeric/near-sorted data |

Blocking is **recall-oriented**: it should rarely separate true duplicates (missed pairs are never recovered). Precision is recovered by the similarity scoring stage. Block size is capped (`max_block_size`); oversized blocks (e.g. many empty key values) are flagged and sub-blocked or skipped to avoid quadratic blowup.

---

## 6. Similarity Algorithms & Thresholds

Per candidate pair, each compared column gets a per-field similarity score in `[0,1]`; field scores combine into a weighted record score.

| Algorithm | Best for | Notes |
|-----------|----------|-------|
| Levenshtein (normalized edit distance) | general short strings, typos | symmetric, deterministic |
| Jaro-Winkler | names, prefixes | boosts common-prefix matches |
| Token-set / Jaccard | multi-word fields, reordering | order-independent |
| Token-sort ratio | reordered phrases | sorts tokens before comparing |
| Numeric closeness | numeric fields | abs/relative tolerance |
| Date proximity | dates | day-distance tolerance |
| Exact-after-normalize | IDs, codes | 1.0 or 0.0 |

```python
@dataclass(frozen=True)
class FieldMatchSpec:
    column: str
    algorithm: str            # "levenshtein" | "jaro_winkler" | "token_set" | ...
    weight: float = 1.0
    field_threshold: float | None = None

@dataclass(frozen=True)
class FuzzyConfig:
    field_specs: tuple[FieldMatchSpec, ...]
    record_threshold: float = 0.90     # combined score to call a match
    blocking: tuple[BlockingSpec, ...] = ()
    max_block_size: int = 5_000
    max_group_diameter: float | None = None
```

Record score = weighted mean (or weighted min, configurable) of field scores. A pair is a match when `record_score ≥ record_threshold`. The **confidence** reported on the group is the aggregate (mean/min) of member pair scores. Thresholds are explicit configuration (never adaptive/learned) to preserve determinism.

---

## 7. Duplicate-Group Output Model

Both tiers emit the same structure, surfaced as `Issue`s (one per group, plus member references) and as a dedicated duplicate-groups view.

```python
@dataclass(frozen=True)
class DuplicateMember:
    row_index: int
    similarity_to_rep: float       # 1.0 for exact tier

@dataclass(frozen=True)
class DuplicateGroup:
    group_id: str                  # deterministic: hash of sorted member indices
    kind: str                      # "exact" | "fuzzy"
    key_columns: tuple[str, ...]
    representative: int            # chosen survivor row index
    members: tuple[DuplicateMember, ...]   # sorted by row_index
    confidence: float              # group-level confidence (1.0 for exact)
    rule_id: str
```

**Representative (survivor) selection** is deterministic and configurable:

| Strategy | Rule |
|----------|------|
| `first` (default) | lowest source row index |
| `last` | highest source row index |
| `most_complete` | fewest empty fields (ties → lowest index) |
| `longest` | longest combined field length (ties → lowest index) |

Each duplicate group produces an `Issue` (severity per the catalog) whose `location` references the group's rows and whose `suggested_fix` describes the dedup/merge action the paired fixer would take.

---

## 8. Merge Strategies

MVP scope: **detection + grouping** are first-class; **merging** is a documented capability with a defined model (deduplication fixers exist for exact tiers; fuzzy merge UI is post-MVP).

Defined merge/dedup strategies:

| Strategy | Behavior | Reversible? |
|----------|----------|-------------|
| Keep representative, drop others | Remove non-survivor rows. | Yes (FixCommand) |
| Field-level merge | Build a merged record by per-field rule (prefer non-empty / longest / survivor / most-frequent). | Yes |
| Coalesce non-conflicting | Fill survivor's empty fields from members; flag conflicts for review. | Yes |
| Tag only | Annotate a `duplicate_group_id` column, no removal. | Yes |

All merges are reversible `FixCommand`s applied to the staging layer; bulk dedup over many groups is one undoable transaction (see [Fix Engine](06-fix-engine.md) and [Undo/Redo](07-undo-redo.md)). The source file is never mutated. Conflicting field merges always require explicit user confirmation with an affected-count preview.

---

## 9. Performance on Large Data

- **Exact tier:** single streaming pass, O(n) with hashing; memory ≈ map of key→indices, spillable to disk for very large key spaces.
- **Fuzzy tier:** O(n · b̄ · c) where b̄ is mean block size and c is per-pair compare cost. Blocking + `max_block_size` keeps this near-linear; similarity compares run only within blocks.
- **Bounded memory:** blocking keys and candidate pairs stream; union-find stores one parent pointer per row.
- **Cancellable:** cooperative cancellation checked between blocks; partial results are discardable.
- **Targets:** consistent with the suite's 1M-row / ~500MB goal — exact dedup within the full-pass budget; fuzzy dedup time scales with chosen blocking strictness and is surfaced as an estimated-cost warning before running on very large inputs.
- Off the UI thread entirely (a `QThread` worker), streaming progress and emitting groups in batches.

---

## 10. UI Hooks

- **Duplicate Groups panel** — lists groups (kind, key columns, member count, confidence), expandable to members; sortable by confidence/size.
- **Inline issue markers** — duplicate rows are flagged in the main grid; selecting an issue navigates to its group.
- **Representative chooser** — per group, the user can override the survivor; choice feeds the merge command.
- **Diff/preview** — proposed merges/dedup show a before/after preview and affected count before commit (see [Diff Viewer UI](../05-ui-ux/06-diff-viewer-ui.md)).
- **Bulk actions** — "Resolve all exact duplicates with strategy X" as a single transaction.
- **Threshold control** — fuzzy threshold and blocking strictness adjustable; re-run updates groups deterministically.

---

## 11. Determinism

- Normalization, hashing, blocking, and scoring are pure functions of input + explicit config — no randomness, no host-locale, no wall-clock.
- `group_id` is derived from the sorted member row indices; members and groups are emitted in a stable sorted order.
- Representative selection has deterministic tie-breaking (lowest row index).
- Union-find clustering is order-independent given the same candidate-pair set, and the candidate-pair set is fully determined by blocking config.
- Same dataset + same config ⇒ identical groups, members, confidences, and ordering, enabling golden-file regression tests.

---

## 12. Configuration Reference

| Key | Type | Default | Meaning |
|-----|------|---------|---------|
| `key_columns` | list[str] | — | Columns forming the composite key (exact). |
| `normalize.*` | NormalizationOptions | see §2 | Match-time normalization. |
| `fuzzy.enabled` | bool | false | Enable fuzzy tier. |
| `fuzzy.field_specs` | list | — | Per-column algorithm + weight. |
| `fuzzy.record_threshold` | float | 0.90 | Match threshold. |
| `fuzzy.combine` | enum | mean | mean / min for combining field scores. |
| `blocking` | list | prefix | Blocking strategies. |
| `max_block_size` | int | 5000 | Cap to prevent quadratic blowup. |
| `representative` | enum | first | Survivor strategy. |
| `max_group_diameter` | float | none | Reject over-broad fuzzy chains. |

---

## 13. Open Questions / Future

- **Cross-dataset deduplication** (matching incoming records against an existing master list).
- **Active blocking auto-tuning** — suggest blocking keys from data profile while staying deterministic.
- **Full fuzzy merge UI** with field-by-field survivorship editor (post-MVP).
- **Persistent match decisions** — remember user merge/no-merge choices across re-runs of the same source.
