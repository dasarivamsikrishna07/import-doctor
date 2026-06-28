# Example Plugins

**Document:** 04-plugins/04-example-plugins.md
**Status:** Draft v1.0
**Last updated:** 2026-06-28
**Related:** [01-plugin-architecture.md](01-plugin-architecture.md), [02-plugin-sdk.md](02-plugin-sdk.md), [03-plugin-lifecycle-and-security.md](03-plugin-lifecycle-and-security.md), [../03-engine/02-validation-rules-catalog.md](../03-engine/02-validation-rules-catalog.md), [../03-engine/04-schema-validation.md](../03-engine/04-schema-validation.md), [../03-engine/06-fix-engine.md](../03-engine/06-fix-engine.md), [../03-engine/09-parsers.md](../03-engine/09-parsers.md), [../03-engine/10-export-engine.md](../03-engine/10-export-engine.md), [../09-adr/ADR-001-no-ai-in-core.md](../09-adr/ADR-001-no-ai-in-core.md)

## Purpose

This document presents six worked example plugin **specifications** — design, manifest, entry point, interface methods, and behavior — one per extension point plus an optional out-of-core AI-assist plugin. They show plugin authors idiomatic patterns and prove the five extension points (and the offline/AI constraints) cover real needs. These are **designs and key signatures/pseudocode, not full implementations**. They use the SDK contracts from [02-plugin-sdk.md](02-plugin-sdk.md) and obey the lifecycle/security model in [03-plugin-lifecycle-and-security.md](03-plugin-lifecycle-and-security.md).

---

## Table of contents

| # | Example | Extension point | Entry-point group |
| --- | --- | --- | --- |
| a | [IBAN/VAT format validation rule](#a-iban--vat-validation-rule) | Rule | `importdoctor.rules` |
| b | [Phone-number normalization fixer](#b-phone-number-normalization-fixer) | Fixer | `importdoctor.fixers` |
| c | [Fixed-width / Parquet parser](#c-fixed-width--parquet-parser) | Parser | `importdoctor.parsers` |
| d | [SQL INSERT / Parquet exporter](#d-sql-insert--parquet-exporter) | Exporter | `importdoctor.exporters` |
| e | [Shopify Products schema pack](#e-shopify-products-schema-pack) | Schema pack | `importdoctor.schemas` |
| f | [Out-of-core AI-assist plugin](#f-out-of-core-ai-assist-plugin-optional) | (composite) | rules/fixers (out-of-core) |

All examples are pure compute except (c)/(d) (need the user-selected file, `filesystem="selected"`) and (f) (optional `network=true`, off by default).

---

## a. IBAN / VAT validation rule

**Purpose.** Flag cells in a bank-account (IBAN, ISO 13616) or tax-id (EU VAT) column that fail format/checksum validation. Targets finance and ERP-consultant users.

**Extension point.** Rule (`importdoctor.rules`), paired optionally with the fixer in (b)-style for whitespace cleanup.

**Manifest.**

```toml
id          = "com.acme.eufin.validate"
name        = "EU Finance Validators (IBAN/VAT)"
version     = "1.0.0"
api_version = "1.2"
author      = "ACME Data Tools"
description = "Validates IBAN and EU VAT numbers, including checksum verification."

[entrypoints]
rules = [
  { name = "iban_format", object = "id_eufin.iban:IbanRule" },
  { name = "vat_format",  object = "id_eufin.vat:VatRule" },
]

[permissions]
network    = false        # checksum math is local & deterministic
filesystem = "none"
```

**Entry point + interface.**

```python
from importdoctor.sdk import BaseRule, RuleScope, Severity, Issue, Location, param, cells

class IbanRule(BaseRule):
    rule_id = "com.acme.eufin.iban"
    title = "IBAN format & checksum"
    scope = RuleScope.CELL
    default_severity = Severity.ERROR
    column = param("column", str, default="iban")
    country_allow = param("countries", list, default=[])    # [] = any

    def evaluate(self, dataset, ctx):
        col = _index_of(dataset, self.column.get(ctx))
        for row in range(dataset.n_rows()):
            ctx.cancel.raise_if_cancelled()
            raw = cells.as_str(dataset.get(row, col))
            norm = raw.replace(" ", "").upper()
            problem = _iban_problem(norm, self.country_allow.get(ctx))   # length/country/mod-97
            if problem:
                yield Issue(self.rule_id, self.default_severity,
                            message=problem,                              # plain language
                            location=Location(row, col, dataset.columns[col].name),
                            suggested_fix=_maybe_strip_spaces_fix(raw, norm, row, col))
```

**Behavior.**

- Deterministic: ISO 13616 length-by-country + mod-97 checksum; no network (no VIES call — that would breach offline; VAT is structural/checksum only).
- Cell-scoped → engine runs it per chunk, streaming issues to the UI.
- For pure whitespace/case issues it attaches a `suggested_fix`; for an invalid checksum it emits an ERROR with no auto-fix (cannot guess the correct number).
- Plain-language messages, e.g. "IBAN checksum is invalid — the number may be mistyped."

---

## b. Phone-number normalization fixer

**Purpose.** Normalize free-form phone numbers to a canonical format (E.164 or a chosen national format). Targets HR/payroll and CRM-style imports.

**Extension point.** Fixer (`importdoctor.fixers`) paired by `rule_id` with a phone-format rule (the rule may be built-in or shipped alongside).

**Manifest.**

```toml
id          = "com.acme.phone"
name        = "Phone Normalizer"
version     = "2.1.0"
api_version = "1.2"
author      = "ACME Data Tools"
description = "Normalizes phone numbers to E.164 or a selected national format."

[entrypoints]
rules  = [{ name = "phone_format", object = "id_phone.rule:PhoneFormatRule" }]
fixers = [{ name = "phone_format", object = "id_phone.fixer:PhoneFixer" }]

[permissions]
network    = false       # uses a bundled offline numbering-plan table
filesystem = "none"
```

**Entry point + interface.**

```python
from importdoctor.sdk import BaseFixer, FixContext, Issue, make_fix, param

class PhoneFixer(BaseFixer):
    rule_id = "com.acme.phone.phone_format"     # MUST match the rule
    bulk_capable = True
    default_region = param("region", str, default="US")
    target = param("format", str, default="E164", choices=["E164", "NATIONAL"])

    def can_fix(self, issue: Issue) -> bool:
        return issue.suggested_fix is not None or _is_parseable(issue)

    def build(self, issue, dataset, ctx: FixContext):
        raw = dataset.get(issue.location.row, issue.location.col)
        canon = _normalize(raw, region=self.default_region.get(ctx),
                           fmt=self.target.get(ctx))            # offline, deterministic
        return make_fix(issue, new_value=canon,
                        label=f"Normalize phone → {canon}")     # reversible FixCommand on staging
```

**Behavior.**

- `build` returns a reversible `FixCommand` (via `make_fix`) targeting the **staging** layer; the host's undo/redo owns the stacks (see [../03-engine/07-undo-redo.md](../03-engine/07-undo-redo.md)).
- `bulk_capable=True` → "Fix All matching" applies one command per matching issue, grouped by the host into a single undoable transaction with an affected-count preview (see [../03-engine/06-fix-engine.md](../03-engine/06-fix-engine.md)).
- Region/format are configurable parameters; numbering-plan data ships in the package (offline). Unparseable numbers are left untouched (the rule still flags them).

---

## c. Fixed-width / Parquet parser

**Purpose.** Add input formats the core does not ship: legacy mainframe **fixed-width** files (finance/ERP) and **Apache Parquet** (analysts). Demonstrates a streaming parser plugin.

**Extension point.** Parser (`importdoctor.parsers`).

**Manifest.**

```toml
id          = "com.acme.parsers.extra"
name        = "Extra Parsers (Fixed-Width, Parquet)"
version     = "1.2.0"
api_version = "1.2"
author      = "ACME Data Tools"
description = "Adds fixed-width and Parquet input parsing."

[entrypoints]
parsers = [
  { name = "fixed_width", object = "id_xparse.fixed:FixedWidthParser" },
  { name = "parquet",     object = "id_xparse.parquet:ParquetParser" },
]

[permissions]
network    = false
filesystem = "selected"     # reads ONLY the file the user opens
```

**Entry point + interface.**

```python
from importdoctor.sdk import BaseParser, ParseContext, param

class FixedWidthParser(BaseParser):
    parser_id = "com.acme.parsers.fixed_width"
    formats = ("txt", "dat", "fwf")
    spec = param("columns", list)        # [(name, start, width), ...] or a copybook ref

    def sniff(self, sample: bytes, hint) -> float:
        return 0.4 if hint.extension in self.formats else 0.0   # low confidence; needs spec

    def parse(self, source, ctx: ParseContext):
        with ctx.capabilities.open_selected("rb") as fh:        # permission-gated
            for line_batch in _read_lines_chunked(fh, ctx.cancel):
                ctx.report_progress(line_batch.pos)
                yield _slice_fixed(line_batch, self.spec.get(ctx))   # -> DatasetChunk
```

**Behavior.**

- Streams `DatasetChunk`s — never loads the whole file (consistent with the large-file strategy; see [../02-architecture/06-large-file-streaming.md](../02-architecture/06-large-file-streaming.md) and [../03-engine/09-parsers.md](../03-engine/09-parsers.md)).
- File access only via `ctx.capabilities.open_selected` under `filesystem="selected"` — the plugin cannot read anything but the file the user chose.
- `sniff` returns a confidence so the host can pick the best parser; fixed-width requires a column spec (parameter or copybook), so its unaided confidence is low.
- The Parquet variant uses `pyarrow` (the plugin's own dependency) to stream row groups; honors `ctx.cancel` between groups.

---

## d. SQL INSERT / Parquet exporter

**Purpose.** Export the cleaned dataset as runnable **SQL `INSERT` statements** (DBAs/ERP) or **Parquet** (analytics). Demonstrates a streaming exporter with options.

**Extension point.** Exporter (`importdoctor.exporters`).

**Manifest.**

```toml
id          = "com.acme.exporters.extra"
name        = "Extra Exporters (SQL, Parquet)"
version     = "1.0.1"
api_version = "1.2"
author      = "ACME Data Tools"
description = "Exports cleaned data as SQL INSERT scripts or Parquet files."

[entrypoints]
exporters = [
  { name = "sql",     object = "id_xexport.sql:SqlInsertExporter" },
  { name = "parquet", object = "id_xexport.parquet:ParquetExporter" },
]

[permissions]
network    = false
filesystem = "selected"     # writes ONLY the destination the user picks
```

**Entry point + interface.**

```python
from importdoctor.sdk import BaseExporter, ExportContext, OptionsSchema, param

class SqlInsertExporter(BaseExporter):
    exporter_id = "com.acme.exporters.sql"
    fmt = "sql"
    options_schema = OptionsSchema([                # rendered as the export options UI
        param("table", str, default="imported_data"),
        param("dialect", str, default="ansi", choices=["ansi", "postgres", "mysql", "tsql"]),
        param("batch_size", int, default=500),
    ])

    def export(self, dataset, dest, options, ctx: ExportContext):
        with ctx.capabilities.open_selected("w") as out:         # permission-gated dest
            out.write(_ddl_comment(dataset, options))
            for chunk in dataset.chunks(options["batch_size"]):  # streaming
                ctx.cancel.raise_if_cancelled()
                out.write(_emit_inserts(chunk, options))         # quoted per dialect
                ctx.report_progress(chunk.end_row)
```

**Behavior.**

- Streams output chunk-by-chunk; no full materialization (see [../03-engine/10-export-engine.md](../03-engine/10-export-engine.md)).
- `options_schema` declares export options the host renders and validates; values per the chosen dialect drive identifier/value quoting (SQL-injection-safe escaping is the exporter's responsibility).
- Writes only to the user-selected destination via `Capabilities`; original source is untouched.
- Can participate in the optional change-log export by reading the applied-fix summary the host passes in `ctx` (informational).

---

## e. Shopify Products schema pack

**Purpose.** Ship a ready-made `Schema` for Shopify product CSV exports so small-business/e-commerce users validate against the known shape in one click. Demonstrates a schema pack.

**Extension point.** Schema pack (`importdoctor.schemas`).

**Manifest.**

```toml
id          = "com.acme.schemas.shopify"
name        = "Shopify Products Schema Pack"
version     = "1.4.0"
api_version = "1.2"
author      = "ACME Data Tools"
description = "Predefined schema for Shopify product CSV exports."

[entrypoints]
schemas = [{ name = "shopify_products", object = "id_shopify.schema:ShopifyProductsPack" }]

[permissions]
network    = false       # pure data
filesystem = "none"
```

**Entry point + interface.**

```python
from importdoctor.sdk import Schema, Column, Constraint   # see ../03-engine/04-schema-validation.md

class ShopifyProductsPack:
    schema_id = "com.acme.schemas.shopify.products"

    def schemas(self):
        return [Schema(
            schema_id=self.schema_id,
            name="Shopify Products",
            columns=[
                Column("Handle", type="string", required=True,
                       constraints=[Constraint.regex(r"^[a-z0-9-]+$"), Constraint.unique()]),
                Column("Title", type="string", required=True),
                Column("Variant SKU", type="string", required=False, constraints=[Constraint.unique()]),
                Column("Variant Price", type="decimal", required=True, constraints=[Constraint.range(min=0)]),
                Column("Variant Inventory Qty", type="integer", required=False, constraints=[Constraint.range(min=0)]),
                Column("Status", type="enum", required=True, constraints=[Constraint.enum(["active","draft","archived"])]),
                # ... remaining Shopify columns ...
            ],
        )]
```

**Behavior.**

- Pure data + light constraint definitions; no executable risk, no permissions.
- The host's schema validator runs it like any `Schema` (see [../03-engine/04-schema-validation.md](../03-engine/04-schema-validation.md)), emitting typed `Issue`s for missing required columns, bad enums, non-unique handles/SKUs, negative prices, etc.
- Users select "Shopify Products" from the schema picker; the pack can also seed a draft schema the user then tweaks.
- Ships any lookup data as package-data (offline).

---

## f. Out-of-core AI-assist plugin (optional)

**Purpose.** Offer optional AI suggestions (e.g., propose a category for a free-text column, or suggest a fuzzy-match merge) **without** putting AI in the deterministic core. This example exists primarily to demonstrate the **ADR-001 boundary** (see [../09-adr/ADR-001-no-ai-in-core.md](../09-adr/ADR-001-no-ai-in-core.md)).

**Extension point.** Composite — contributes advisory rules/fixers, but every AI output is a **non-binding suggestion** the user must accept, and AI **never gates** the core validation path.

**Manifest.**

```toml
id          = "com.acme.ai.assist"
name        = "AI Assist (Suggestions Only)"
version     = "0.3.0"
api_version = "1.2"
author      = "ACME Labs"
description = "Optional AI-generated suggestions. Never part of the deterministic core."

[entrypoints]
rules  = [{ name = "ai_category_suggest", object = "id_ai.rule:AiCategorySuggest" }]
fixers = [{ name = "ai_category_suggest", object = "id_ai.fixer:AiCategoryFixer" }]

[permissions]
network    = false       # DEFAULT: off. Local model only unless user explicitly grants network.
filesystem = "none"
```

**Entry point + interface.**

```python
from importdoctor.sdk import BaseRule, RuleScope, Severity, Issue, Location

class AiCategorySuggest(BaseRule):
    rule_id = "com.acme.ai.assist.category"
    title = "AI: suggested category (advisory)"
    scope = RuleScope.COLUMN
    default_severity = Severity.INFO          # INFO only — never ERROR/blocking

    def evaluate(self, dataset, ctx):
        if not ctx.capabilities.has("ai_backend"):   # backend optional; absent => no-op
            return
        for row, text in _sample_rows(dataset, ctx):
            ctx.cancel.raise_if_cancelled()
            suggestion = ctx.capabilities.ai_backend.suggest_category(text)  # local or granted-net
            if suggestion.confidence >= ctx.params.get("min_conf", 0.8):
                yield Issue(self.rule_id, Severity.INFO,
                            message=f"AI suggests category “{suggestion.label}” "
                                    f"({suggestion.confidence:.0%}). Review before applying.",
                            location=Location(row, _col(dataset), None),
                            suggested_fix=_advisory_fix(row, suggestion))
```

**How AI stays OUT of the deterministic core.**

| Guarantee | Mechanism |
| --- | --- |
| Core determinism preserved | AI lives only in this plugin; the engine's correctness never depends on it. Disabling the plugin changes nothing about core results. |
| Suggestions are non-binding | AI issues are `Severity.INFO`; fixes are advisory and require explicit user acceptance via the normal preview/Apply flow. They are never auto-applied and never affect the health score's deterministic dimensions. |
| Reproducibility unaffected | Core "same input → same issues/fixes" holds because AI output is excluded from the deterministic result set and clearly labeled as advisory. |
| Offline by default | `network=false` default. A purely local model can run with no network; a remote model needs explicit `network=true` + trust prompt and is refused under `offline_locked` (see [03 §6](03-plugin-lifecycle-and-security.md)). |
| Optional backend | If no AI backend capability is present, the rule is a no-op — the plugin degrades to nothing rather than failing. |

This makes the AI-assist a clean illustration of the plugin model's value: a capability the product can offer **without compromising** the no-AI-in-core, offline, and determinism guarantees.

---

## Cross-cutting notes

- Every example depends **only** on `importdoctor-sdk` (see packaging in [02 §8](02-plugin-sdk.md)).
- Every example is least-privilege: pure-compute plugins declare no permissions; I/O plugins declare `filesystem="selected"`; only the optional AI plugin can request `network`, and only with explicit consent.
- All examples are deterministic except the explicitly-advisory AI plugin, satisfying ADR-001.
- All run inside the per-invocation isolation guard and honor `ctx.cancel`, so a failure or hang degrades one feature, not the app (see [03 §7](03-plugin-lifecycle-and-security.md)).

See [02-plugin-sdk.md](02-plugin-sdk.md) for the base-class contracts these examples implement and [03-plugin-lifecycle-and-security.md](03-plugin-lifecycle-and-security.md) for how each is discovered, trusted, run, and contained.
