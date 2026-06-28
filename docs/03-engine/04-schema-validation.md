# Schema Validation

**Document:** 03-engine/04-schema-validation.md
**Status:** Draft v1.0
**Last updated:** 2026-06-28
**Related:** [Rule Engine](01-rule-engine.md), [Validation Rules Catalog](02-validation-rules-catalog.md), [Duplicate Detection](03-duplicate-detection.md), [Fix Engine](06-fix-engine.md), [Health Score](05-health-score.md), [Session Management](../02-architecture/09-session-management.md), [Plugin SDK](../04-plugins/02-plugin-sdk.md), [Domain Model](../02-architecture/02-domain-model.md)

## Purpose

Schema validation lets users declare what their data *should* look like — column names, types, requiredness, and constraints — and validate a `Dataset` against that contract, producing typed `Issue`s. This document specifies the `Schema` model, the `SchemaValidator` port, the JSON schema definition format, schema inference from a sample, the validation flow, save/load/versioning, header mapping (incoming columns → schema columns), and reuse of schemas as import profiles. Validation is deterministic and offline (ADR-001).

## Table of Contents

1. [Schema Model](#1-schema-model)
2. [Constraints](#2-constraints)
3. [The SchemaValidator Port](#3-the-schemavalidator-port)
4. [Schema Definition Format (JSON)](#4-schema-definition-format-json)
5. [Schema Inference (Draft Schema)](#5-schema-inference-draft-schema)
6. [Validating a Dataset Against a Schema](#6-validating-a-dataset-against-a-schema)
7. [Header Mapping](#7-header-mapping)
8. [Save / Load / Versioning](#8-save--load--versioning)
9. [Reuse as Import Profiles](#9-reuse-as-import-profiles)
10. [Determinism](#10-determinism)
11. [Failure Modes & Edge Cases](#11-failure-modes--edge-cases)
12. [Open Questions / Future](#12-open-questions--future)

---

## 1. Schema Model

A `Schema` is a pure-domain value object: an ordered list of column definitions plus dataset-level options. It lives in `domain/` and imports nothing heavy.

```python
@dataclass(frozen=True)
class ColumnSchema:
    name: str                          # canonical column name
    type: ColumnType                   # STRING|INTEGER|DECIMAL|BOOLEAN|DATE|DATETIME|EMAIL|...
    required: bool = False             # non-empty required
    constraints: "Constraints" = Constraints()
    description: str = ""
    aliases: tuple[str, ...] = ()      # known incoming header variants (for mapping)
    default: Any | None = None         # value used by completeness fixer

@dataclass(frozen=True)
class Schema:
    schema_id: str
    name: str
    version: int
    columns: tuple[ColumnSchema, ...]
    allow_extra_columns: bool = True   # tolerate unmapped incoming columns
    primary_key: tuple[str, ...] = ()  # uniqueness over these columns
    case_insensitive_headers: bool = True
```

Supported `ColumnType`s (built-in): `STRING`, `INTEGER`, `DECIMAL`, `BOOLEAN`, `DATE`, `DATETIME`, `TIME`, `EMAIL`, `PHONE`, `URL`, `ENUM`. Plugins may register additional types via the [Plugin SDK](../04-plugins/02-plugin-sdk.md).

---

## 2. Constraints

Constraints are declarative and map one-to-one onto catalog rules (the schema *drives* those rules — see [Validation Rules Catalog §7](02-validation-rules-catalog.md)).

```python
@dataclass(frozen=True)
class Constraints:
    regex: str | None = None           # -> validity.regex_constraint
    min: float | str | None = None     # -> validity.range_min_max (numeric/date)
    max: float | str | None = None
    min_len: int | None = None         # -> validity.length_constraint
    max_len: int | None = None
    enum: tuple[str, ...] | None = None # -> validity.enum_allowed_values
    unique: bool = False               # -> uniqueness.column_unique
    format: str | None = None          # type-specific format, e.g. date pattern
    nullable: bool = True              # interacts with required
```

| Constraint | Emitted rule_id | Severity (default) |
|------------|-----------------|--------------------|
| `required` | `completeness.required_missing` | ERROR |
| `regex` | `validity.regex_constraint` | ERROR |
| `min`/`max` | `validity.range_min_max` | ERROR |
| `min_len`/`max_len` | `validity.length_constraint` | WARNING |
| `enum` | `validity.enum_allowed_values` | ERROR |
| `unique` | `uniqueness.column_unique` | ERROR |
| `type` | `validity.type_mismatch` | ERROR |
| `format` (date/etc.) | `validity.date_format` / `validity.*_format` | WARNING |

---

## 3. The SchemaValidator Port

`SchemaValidator` is a domain port. It compiles a `Schema` into the equivalent set of configured catalog rules, then runs them through the standard [Rule Engine](01-rule-engine.md) — so schema issues stream and score identically to ad-hoc validation.

```python
class SchemaValidator(Protocol):
    def compile(self, schema: Schema, mapping: "HeaderMapping") -> "ExecutionPlan":
        """Translate schema + header mapping into engine rule configuration."""

    def validate(self, dataset: Dataset, schema: Schema,
                 mapping: HeaderMapping, sink: IssueSink,
                 cancel: CancelToken) -> RuleResult:
        """Run schema-derived rules over the dataset, streaming Issues."""

    def infer(self, sample: Dataset, options: "InferenceOptions") -> Schema:
        """Produce a draft Schema from a sample of rows."""
```

Compiling rather than re-implementing validation means: one execution model, one determinism guarantee, one set of paired fixers. Schema issues carry the same `rule_id`s as the catalog, so the [Fix Engine](06-fix-engine.md) repairs them with existing fixers.

---

## 4. Schema Definition Format (JSON)

Schemas serialize to JSON (loadable/saveable via `ConfigStore`/`SessionStore`). Example:

```json
{
  "schema_id": "payroll.employee.v3",
  "name": "Payroll — Employee Master",
  "version": 3,
  "allow_extra_columns": false,
  "case_insensitive_headers": true,
  "primary_key": ["employee_id"],
  "columns": [
    {
      "name": "employee_id",
      "type": "STRING",
      "required": true,
      "aliases": ["emp_id", "EmployeeID", "ID"],
      "constraints": { "regex": "^E[0-9]{6}$", "unique": true }
    },
    {
      "name": "email",
      "type": "EMAIL",
      "required": true,
      "aliases": ["e-mail", "mail"]
    },
    {
      "name": "hire_date",
      "type": "DATE",
      "required": true,
      "constraints": { "format": "%Y-%m-%d", "min": "1990-01-01" }
    },
    {
      "name": "department",
      "type": "ENUM",
      "required": true,
      "constraints": { "enum": ["FIN", "HR", "ENG", "OPS"] }
    },
    {
      "name": "salary",
      "type": "DECIMAL",
      "required": true,
      "constraints": { "min": 0, "max": 1000000 }
    },
    {
      "name": "country",
      "type": "STRING",
      "required": false,
      "default": "US",
      "constraints": { "max_len": 2 }
    }
  ]
}
```

The format is versioned by a top-level `format_version` (omitted above for brevity) so the loader can migrate older files.

---

## 5. Schema Inference (Draft Schema)

To bootstrap, the validator can infer a **draft** schema from a sample (first N rows or a reservoir sample). Inference is heuristic-but-deterministic (fixed rules, no AI).

```python
@dataclass(frozen=True)
class InferenceOptions:
    sample_rows: int = 1000
    type_confidence: float = 0.95      # fraction of cells matching a type to assign it
    infer_enum_max_cardinality: int = 25
    infer_required_threshold: float = 1.0   # 100% non-empty => required
    infer_regex: bool = False          # attempt pattern synthesis for ID-like columns
```

Inference logic per column (deterministic order):

1. **Type** — test cells against types in a fixed precedence (BOOLEAN → INTEGER → DECIMAL → DATE/DATETIME → EMAIL/URL/PHONE → STRING); pick the most specific type matched by ≥ `type_confidence` of non-empty cells.
2. **Required** — set `required=true` if non-empty ratio ≥ `infer_required_threshold`.
3. **Enum** — if distinct non-empty values ≤ `infer_enum_max_cardinality`, propose `enum`.
4. **Range** — for numeric/date columns, propose `min`/`max` from observed extremes (as suggestions, off by default).
5. **Length** — propose `max_len` from observed maxima for strings.
6. **Unique** — propose `unique=true` if all sampled values distinct and column looks like a key.

The result is a **draft** the user reviews and edits before saving — inferred constraints are presented as suggestions, not silently enforced. Inference over a sample is clearly labeled (extremes/uniqueness from a sample are not guarantees over the full dataset).

---

## 6. Validating a Dataset Against a Schema

```
Schema + Dataset
      │
      ▼
HeaderMapping (incoming columns → schema columns)   ── §7
      │
      ▼
SchemaValidator.compile → ExecutionPlan (schema-derived rules)
      │
      ▼
Rule Engine run (streaming) ── 01-rule-engine.md
      │
      ├─► typed Issues (rule_id, severity, message, location, suggested_fix)
      └─► RuleResult ─► Health Score (05-health-score.md)
```

Dataset-level schema checks emitted in addition to per-cell rules:

| Check | rule_id | Condition |
|-------|---------|-----------|
| Missing required column | `structure.header_mismatch` | A required schema column has no incoming mapping. |
| Extra/unmapped column | `structure.header_mismatch` | Incoming column with no schema target and `allow_extra_columns=false`. |
| Primary-key uniqueness | `uniqueness.column_unique` / `uniqueness.duplicate_key` | Duplicate values over `primary_key`. |
| Header order/name drift | `structure.header_mismatch` | Header names differ from schema (when strict). |

Each per-cell violation produces an `Issue` whose `rule_id` ties to a paired fixer where one exists (e.g. type coercion, date normalization, enum snapping, default fill).

---

## 7. Header Mapping

Incoming files rarely have headers matching the schema exactly. `HeaderMapping` binds incoming columns to schema columns before validation.

```python
@dataclass(frozen=True)
class HeaderMapping:
    schema_id: str
    pairs: tuple[tuple[str, str], ...]   # (incoming_header, schema_column_name)
    unmapped_incoming: tuple[str, ...]
    unmapped_schema: tuple[str, ...]     # schema columns with no source (error if required)
```

**Auto-mapping algorithm (deterministic):**

1. Exact match (respecting `case_insensitive_headers`).
2. Alias match against each `ColumnSchema.aliases`.
3. Normalized match (trim, casefold, strip non-alphanumerics: `"E-Mail"` ↔ `email`).
4. Fuzzy suggestion (similarity ≥ threshold) — presented as a *suggestion*, never auto-applied silently.

Unresolved or fuzzy mappings surface in the **Header Mapping UI** where the user confirms/edits before running. A confirmed mapping is saved with the schema/profile so the next file with the same layout maps automatically. Required schema columns left unmapped raise an ERROR before validation begins.

---

## 8. Save / Load / Versioning

- Schemas serialize to JSON and persist via the `ConfigStore`/`SessionStore` ports (atomic temp-and-rename writes).
- `schema_id` + `version` identify a schema; editing a saved schema bumps `version`.
- Sessions store a reference (`schema_id@version`) plus the resolved `HeaderMapping`, so reopening a session reproduces validation exactly.
- A `format_version` enables forward migration of the on-disk format; the loader upgrades older files and reports unsupported newer ones with a plain-language error.
- Schemas are also discoverable from plugins via the `importdoctor.schemas` entry-point group (shipping domain-specific schema packs).

---

## 9. Reuse as Import Profiles

A schema combines with a rule profile to form a reusable **import profile** (see [Rule Engine §8](01-rule-engine.md)): `{active schema + header mapping + enabled rules + parameter/severity overrides}`. This is the unit users save per recurring import ("Monthly Payroll CSV"). Selecting a profile on import:

1. Applies the schema's expected columns and constraints.
2. Auto-maps headers (then prompts for any unresolved).
3. Enables the right rules with the right parameters.
4. Runs validation, streaming typed issues and computing the health score.

This makes repeated imports of the same data shape a one-click, deterministic operation.

---

## 10. Determinism

- Inference, mapping, and validation are pure functions of input + explicit options.
- Type precedence, alias resolution, and tie-breaking are fixed and ordered.
- No host-locale dependence: date/number formats come from schema `format`/options, not the OS locale.
- Validation reuses the deterministic [Rule Engine](01-rule-engine.md), so schema runs are golden-file testable (input + schema ⇒ exact issue set and order).

---

## 11. Failure Modes & Edge Cases

| Situation | Behavior |
|-----------|----------|
| Required column unmapped | ERROR raised before run; user must map or relax requiredness. |
| Incoming has extra columns, `allow_extra_columns=false` | `structure.header_mismatch` ERROR per extra column. |
| Type conflict (column declared INTEGER, data has decimals) | `validity.type_mismatch` issues; fixer coerces where safe. |
| Enum value not in set | `validity.enum_allowed_values` ERROR; fixer offers nearest allowed value. |
| Inferred constraints too strict on full data | Inference is sample-based and draft-only; user reviews; running surfaces violations rather than corrupting data. |
| Schema file from a newer app version | Loader reports unsupported `format_version` with actionable message; no partial load. |
| Duplicate column names in incoming file | `structure.duplicate_header` handled before mapping (suffix-disambiguated). |
| Empty dataset | Structural checks (required columns present) still run; per-cell rules no-op. |

---

## 12. Open Questions / Future

- **Conditional/cross-field constraints in schema** (e.g. `state` required when `country=US`) as first-class schema syntax (currently via `accuracy.cross_field_logic` rule config).
- **Schema diffing & migration** — compare two schema versions and report breaking changes.
- **Standard schema library** — shipped packs (common ERP/HR/finance layouts) as plugins.
- **Import/export to external schema standards** (JSON Schema, Frictionless Table Schema) via adapters.
- **Per-column locale overrides** for date/number formats within one schema.
