# Validation Rules Catalog

**Document:** 03-engine/02-validation-rules-catalog.md
**Status:** Draft v1.0
**Last updated:** 2026-06-28
**Related:** [Rule Engine](01-rule-engine.md), [Duplicate Detection](03-duplicate-detection.md), [Schema Validation](04-schema-validation.md), [Health Score](05-health-score.md), [Fix Engine](06-fix-engine.md), [Plugin SDK](../04-plugins/02-plugin-sdk.md)

## Purpose

This is the reference catalog of Import Doctor's built-in validation rules. Each rule has a stable `rule_id`, a category, a default severity, the data-quality dimension it scores, the problem it detects, its parameters, and whether a paired fixer exists (and what the fix does). Rules are grouped by data-quality **dimension**: Completeness, Validity, Uniqueness, Consistency, Accuracy. Determinism, severities, and parameter resolution are defined in [Rule Engine](01-rule-engine.md).

## How to read this catalog

- **rule_id** — stable identifier; the paired fixer (if any) registers under the same id.
- **Category** — Cell / Column / Row / Cross-row / Dataset (drives execution planning).
- **Sev** — default severity: `ERR` (Error), `WARN` (Warning), `INFO`. Overridable per profile/session.
- **Fixer** — Y if a paired `Fixer` exists; the **Fix behavior** column describes the repair.
- All fixes apply to the in-memory **staging** layer and are reversible `FixCommand`s; the source file is never mutated (see [Fix Engine](06-fix-engine.md)).

Conventions for parameters: every rule also accepts an implicit `severity` override and an implicit `columns` scope (which columns it applies to). These are omitted from per-rule parameter lists below.

---

## 1. Completeness

Rules that detect missing or absent data. Scored against the **Completeness** dimension in the [Health Score](05-health-score.md).

| rule_id | Category | Sev | Detects | Parameters | Fixer | Fix behavior |
|---------|----------|-----|---------|------------|:----:|--------------|
| `completeness.required_missing` | Cell | ERR | Empty/null value in a column marked required (by schema or param). | `treat_empty_as_null` (bool, true) | Y | Insert configured default, or flag for manual entry; can drop the row (opt-in). |
| `completeness.null_vs_empty` | Cell | INFO | Ambiguous emptiness: empty string vs explicit null vs whitespace-only. | `policy` (enum: `null`/`empty`, default `null`) | Y | Normalize all empties to chosen canonical form. |
| `completeness.placeholder_null` | Cell | WARN | Sentinel placeholders meaning "missing" (`N/A`, `NA`, `-`, `null`, `none`, `#N/A`, `TBD`). | `tokens` (list), `case_insensitive` (bool, true) | Y | Replace placeholder with true null/empty per policy. |
| `completeness.whole_row_empty` | Row | WARN | Entire row blank (all cells empty). | — | Y | Remove the empty row. |
| `completeness.whole_column_empty` | Column | WARN | Entire column empty across the dataset. | — | Y | Drop the empty column (opt-in). |
| `completeness.partial_record` | Row | WARN | Row missing a configurable minimum number of populated fields. | `min_populated` (int) | N | — |
| `completeness.conditional_required` | Row | ERR | Field required only when another field has a value (e.g. `state` required if `country=US`). | `when` (expr), `require` (col) | Y | Prompt/default the dependent field. |

---

## 2. Validity

Rules that check whether a value conforms to its expected type, format, or domain. Scored against **Validity**.

### 2.1 Type & number formatting

| rule_id | Category | Sev | Detects | Parameters | Fixer | Fix behavior |
|---------|----------|-----|---------|------------|:----:|--------------|
| `validity.type_mismatch` | Cell | ERR | Value not parseable as the column's declared/inferred type. | `type` (enum), `coerce` (bool) | Y | Coerce to type where unambiguous; else flag. |
| `validity.number_cleanup` | Cell | WARN | Numbers polluted by thousands separators, spaces, stray symbols (`1,234`, `1 234`). | `thousands_sep` (str/auto), `strip_chars` (list) | Y | Strip separators/noise → clean numeric string. |
| `validity.currency_cleanup` | Cell | WARN | Currency symbols/codes embedded in numeric values (`$1,200.00`, `EUR 50`). | `symbols` (list), `keep_symbol` (bool, false) | Y | Remove symbol/code, normalize to numeric; optionally store currency to a sibling column. |
| `validity.decimal_separator` | Cell/Column | WARN | Inconsistent decimal separator (comma vs dot), or locale mismatch (`1.234,56`). | `target` (enum `dot`/`comma`), `source_locale` | Y | Convert to target decimal/grouping convention. |
| `validity.leading_zero_loss` | Cell/Column | WARN | Numeric coercion has stripped significant leading zeros (zip codes, IDs). | `min_width` (int/auto) | Y | Re-pad to detected width and mark column as text. |
| `validity.text_vs_number` | Column | WARN | Identifier column auto-typed as number (loses formatting/precision). | `id_hint` (regex) | Y | Force column to text type, preserve original string form. |
| `validity.scientific_notation` | Cell | WARN | Long numeric/IDs rendered in scientific notation (`1.23E+11`). | `expand` (bool, true) | Y | Expand to full decimal/integer string; mark as text if an ID. |
| `validity.precision_overflow` | Cell | INFO | Float precision beyond a configured number of decimals. | `max_decimals` (int) | Y | Round/truncate to configured precision. |
| `validity.boolean_format` | Cell | INFO | Inconsistent boolean tokens (`Y/N`, `1/0`, `true/false`, `yes/no`). | `true_tokens`, `false_tokens`, `target` | Y | Normalize to canonical boolean representation. |

### 2.2 Dates & time

| rule_id | Category | Sev | Detects | Parameters | Fixer | Fix behavior |
|---------|----------|-----|---------|------------|:----:|--------------|
| `validity.date_format` | Cell/Column | WARN | Dates not matching the expected/target format, or mixed formats in one column. | `target_format` (str, ISO 8601), `dayfirst` (bool), `formats` (list) | Y | Parse with detected/declared format → normalize to `target_format`. |
| `validity.date_invalid` | Cell | ERR | Unparseable or impossible dates (`2023-02-30`, `13/13/2020`). | `formats` (list) | N | — (manual correction). |
| `validity.date_ambiguous` | Column | WARN | Column where day/month order is genuinely ambiguous (values ≤ 12). | — | N | — (prompts user to declare order). |
| `validity.date_range_sanity` | Cell | INFO | Dates outside a plausible window (future birthdates, year < 1900). | `min_date`, `max_date` | N | — |
| `validity.time_format` | Cell | INFO | Inconsistent time formats (12h/24h, missing seconds). | `target_format` | Y | Normalize to target time format. |
| `validity.timezone_consistency` | Column | INFO | Mixed/naive vs aware timestamps. | `target_tz` | Y | Normalize/annotate timezone. |

### 2.3 Pattern & domain formats

| rule_id | Category | Sev | Detects | Parameters | Fixer | Fix behavior |
|---------|----------|-----|---------|------------|:----:|--------------|
| `validity.email_format` | Cell | WARN | Malformed email addresses. | `allow_display_name` (bool) | Y | Trim/lowercase domain; fix obvious typos (spaces, double `@`) where safe. |
| `validity.phone_format` | Cell | WARN | Phone numbers not matching expected pattern / region. | `region` (str), `target_format` (E.164/national) | Y | Normalize to target format; strip separators. |
| `validity.url_format` | Cell | INFO | Malformed URLs / missing scheme. | `require_scheme` (bool) | Y | Add scheme, trim, percent-encode where unambiguous. |
| `validity.regex_constraint` | Cell | ERR | Value fails a user-supplied regex constraint. | `pattern` (regex), `flags` | N | — |
| `validity.enum_allowed_values` | Cell | ERR | Value not in the allowed set. | `values` (list), `case_insensitive` (bool) | Y | Snap to nearest allowed value (fuzzy match) when confident; else flag. |
| `validity.range_min_max` | Cell | ERR | Numeric/date value outside `[min, max]`. | `min`, `max`, `inclusive` (bool) | N | — |
| `validity.length_constraint` | Cell | WARN | String length outside `[min_len, max_len]`. | `min_len`, `max_len` | Y | Truncate over-length (opt-in) / flag under-length. |
| `validity.charset_constraint` | Cell | WARN | Characters outside an allowed class (e.g. ASCII-only field). | `allowed` (enum/regex) | Y | Transliterate/strip disallowed chars. |
| `validity.checksum` | Cell | ERR | Failing checksum/format-validated codes (IBAN, credit card Luhn, EAN/UPC). | `scheme` (enum) | N | — |

---

## 3. Uniqueness

Rules that detect duplication. Scored against **Uniqueness**. Cross-row mechanics (hashing, blocking, fuzzy similarity, grouping) are specified in [Duplicate Detection](03-duplicate-detection.md).

| rule_id | Category | Sev | Detects | Parameters | Fixer | Fix behavior |
|---------|----------|-----|---------|------------|:----:|--------------|
| `uniqueness.column_unique` | Cross-row | ERR | Duplicate values in a column declared unique (primary/business key). | `columns` (list) | Y | Keep-first / keep-last / drop duplicates (opt-in, previewed). |
| `uniqueness.duplicate_row_exact` | Cross-row | WARN | Fully identical rows (all columns). | `ignore_columns` (list) | Y | Remove exact duplicate rows, keep representative. |
| `uniqueness.duplicate_key` | Cross-row | ERR | Duplicate composite key over selected columns. | `key_columns` (list), `normalize` (bool) | Y | Deduplicate by key with chosen survivor strategy. |
| `uniqueness.fuzzy_duplicate` | Cross-row | WARN | Near-duplicate rows by similarity (typos, casing, spacing). | `columns`, `algorithm`, `threshold`, `blocking` | N (MVP) | Grouping only; merge is a documented capability — see [Duplicate Detection](03-duplicate-detection.md). |
| `uniqueness.cross_field_dup` | Cross-row | INFO | Same entity appearing under different keys (e.g. same email, different IDs). | `match_columns` (list) | N | — |

---

## 4. Consistency

Rules that detect internal inconsistency, formatting drift, and structural problems. Scored against **Consistency**.

### 4.1 Whitespace, encoding & invisible characters

| rule_id | Category | Sev | Detects | Parameters | Fixer | Fix behavior |
|---------|----------|-----|---------|------------|:----:|--------------|
| `whitespace.trim` | Cell | WARN | Leading/trailing whitespace. | `trim_internal` (bool, false) | Y | Strip leading/trailing (and optionally collapse internal) whitespace. |
| `whitespace.collapse_internal` | Cell | INFO | Multiple consecutive internal spaces/tabs. | — | Y | Collapse runs of whitespace to a single space. |
| `whitespace.nbsp` | Cell | WARN | Non-breaking spaces (U+00A0) and other unicode spaces masquerading as spaces. | `replace_with` (str, " ") | Y | Replace NBSP/zero-width/thin spaces with normal space or remove. |
| `encoding.non_printable` | Cell | WARN | Non-printable / control characters (`\x00`–`\x1F`, DEL). | `strip` (bool, true) | Y | Strip or escape control characters. |
| `encoding.bom` | Dataset | INFO | Byte-order mark present in file/first cell (UTF-8/UTF-16 BOM). | — | Y | Remove BOM. |
| `encoding.mojibake` | Cell/Column | WARN | Mis-decoded text (e.g. `Ã©` for `é`), double-encoding artifacts. | `source_encoding` (auto) | Y | Re-decode using detected source encoding. |
| `encoding.zero_width` | Cell | INFO | Zero-width spaces/joiners (U+200B, U+FEFF, U+200D). | — | Y | Remove zero-width characters. |
| `encoding.line_break_in_cell` | Cell | INFO | Embedded CR/LF inside a cell value. | `replace_with` (str) | Y | Replace embedded newlines with space or chosen token. |
| `encoding.unicode_normalize` | Cell | INFO | Mixed Unicode normalization forms (NFC vs NFD). | `form` (enum NFC/NFD/NFKC, default NFC) | Y | Normalize to chosen form. |

### 4.2 Casing & textual normalization

| rule_id | Category | Sev | Detects | Parameters | Fixer | Fix behavior |
|---------|----------|-----|---------|------------|:----:|--------------|
| `casing.normalize` | Cell/Column | INFO | Inconsistent casing within a column. | `style` (enum: `lower`/`upper`/`title`/`sentence`) | Y | Apply chosen casing style. |
| `casing.email_lowercase` | Cell | INFO | Mixed-case emails. | — | Y | Lowercase (domain at minimum). |
| `consistency.value_canonicalize` | Column | INFO | Synonyms/variants of the same value (`USA`/`U.S.A.`/`United States`). | `mapping` (dict) | Y | Map variants to canonical value. |
| `consistency.abbreviation` | Cell | INFO | Inconsistent abbreviations (`St.` vs `Street`). | `mapping` (dict) | Y | Standardize per mapping. |

### 4.3 Structure & per-column consistency

| rule_id | Category | Sev | Detects | Parameters | Fixer | Fix behavior |
|---------|----------|-----|---------|------------|:----:|--------------|
| `structure.column_count` | Row | ERR | Row has more/fewer fields than the header. | `expected` (int/auto) | Y | Pad short rows / flag/trim long rows (previewed). |
| `structure.header_mismatch` | Dataset | ERR | Header row missing, duplicated, or not matching expected schema headers. | `expected_headers` (list) | Y | Map/rename headers (see header mapping in [Schema Validation](04-schema-validation.md)). |
| `structure.duplicate_header` | Dataset | WARN | Two columns share the same header name. | — | Y | Disambiguate by suffixing. |
| `structure.empty_header` | Dataset | WARN | Blank/unnamed column header. | — | Y | Assign generated name (`column_n`). |
| `structure.mixed_delimiter` | Dataset | WARN | Inconsistent delimiters detected across rows (comma vs semicolon vs tab). | — | N | — (re-parse with corrected dialect). |
| `consistency.type_per_column` | Column | WARN | A column mixing types (mostly numbers with stray text, or vice versa). | `dominant_threshold` (float, 0.95) | Y | Coerce minority to dominant type where safe; else flag. |
| `consistency.format_per_column` | Column | WARN | A column mixing formats (mixed date formats, mixed number formats). | — | Y | Normalize to the column's dominant/declared format. |
| `consistency.unit_per_column` | Column | INFO | Mixed units of measure in one column (`kg`/`g`, `cm`/`m`). | `target_unit` | Y | Convert to target unit (where convertible). |
| `consistency.sign_convention` | Column | INFO | Mixed negative-number conventions (`-5` vs `(5)` accounting style). | `target` (enum) | Y | Normalize negative representation. |
| `consistency.referential` | Cross-row/Dataset | ERR | Value in a column not present in a referenced key set (foreign-key style). | `ref_dataset`/`ref_values` | N | — |

---

## 5. Accuracy

Rules that flag values likely to be wrong even if syntactically valid. Scored against **Accuracy**. These are heuristic-but-deterministic (fixed thresholds, no AI).

| rule_id | Category | Sev | Detects | Parameters | Fixer | Fix behavior |
|---------|----------|-----|---------|------------|:----:|--------------|
| `accuracy.numeric_outlier` | Column | INFO | Statistical outliers (e.g. > k·IQR or z-score) in a numeric column. | `method` (enum IQR/zscore), `k`/`z` | N | — (review). |
| `accuracy.truncation` | Cell | WARN | Likely truncated values (length exactly at a known field cap, trailing ellipsis). | `cap` (int) | N | — |
| `accuracy.suspicious_default` | Column | INFO | Over-represented placeholder/default values (e.g. `0`, `1900-01-01`, `test`). | `tokens` (list), `freq_threshold` | N | — |
| `accuracy.cross_field_logic` | Row | WARN | Logically inconsistent fields (`end_date` < `start_date`, `total` ≠ `sum(parts)`). | `expr` (constraint) | N | — |
| `accuracy.range_anomaly` | Cell | INFO | Plausible-type but implausible-magnitude values (age 250, quantity 1e9). | `min`, `max` | N | — |
| `accuracy.duplicate_id_diff_data` | Cross-row | WARN | Same key with conflicting attribute values across rows. | `key_columns`, `compare_columns` | N | — |
| `accuracy.format_anomaly` | Column | INFO | A few values deviating from the column's dominant pattern (likely data-entry error). | `pattern` (auto) | N | — |

---

## 6. Dimension → Rule summary

| Dimension | Built-in rule count (approx.) | Representative rules |
|-----------|------------------------------|----------------------|
| Completeness | 7 | required_missing, null_vs_empty, placeholder_null |
| Validity | 24 | type_mismatch, date_format, email_format, enum_allowed_values, range_min_max |
| Uniqueness | 5 | column_unique, duplicate_row_exact, duplicate_key, fuzzy_duplicate |
| Consistency | 22 | whitespace.trim, encoding.nbsp, casing.normalize, structure.column_count, type_per_column |
| Accuracy | 7 | numeric_outlier, truncation, cross_field_logic, range_anomaly |

Total built-in catalog: **60+** rules. Each `rule_id` is stable across releases (deprecations are aliased, never silently removed).

---

## 7. Severity & parameter notes

- Default severities above are starting points; any rule's severity is overridable per profile/session (see [Rule Engine §7](01-rule-engine.md)).
- Rules marked **Fixer: N** are detection-only by design (the safe repair is human judgment). Plugins may supply fixers for these under the same `rule_id` via the [Plugin SDK](../04-plugins/02-plugin-sdk.md).
- Constraint-style rules (`regex_constraint`, `enum_allowed_values`, `range_min_max`, `length_constraint`, `column_unique`) are also driven directly by an active **Schema** — see [Schema Validation](04-schema-validation.md), which emits the same typed issues through these rule_ids.

---

## 8. Open Questions / Future

- **Address parsing/standardization** rule pack (postal formats) — candidate plugin.
- **Locale-aware name normalization** — candidate plugin.
- **Configurable rule severity by column** beyond per-rule (per-rule-per-column overrides).
- **Fixer additions** for currently detection-only Accuracy rules where a deterministic safe repair exists.
