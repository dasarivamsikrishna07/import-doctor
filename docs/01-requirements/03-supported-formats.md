# Supported Formats

**Document:** 01-requirements/03-supported-formats.md
**Status:** Draft v1.0
**Last updated:** 2026-06-28
**Related:** [01-functional-requirements.md](01-functional-requirements.md), [02-non-functional-requirements.md](02-non-functional-requirements.md), [../03-engine/09-parsers.md](../03-engine/09-parsers.md), [../03-engine/10-export-engine.md](../03-engine/10-export-engine.md), [../02-architecture/02-domain-model.md](../02-architecture/02-domain-model.md), [../02-architecture/06-large-file-streaming.md](../02-architecture/06-large-file-streaming.md), [../09-adr/ADR-004-parsing-libraries.md](../09-adr/ADR-004-parsing-libraries.md)

## Purpose

This document specifies, per supported file format, the parsing approach and library, streaming behavior, edge cases, limitations, round-trip/export fidelity, and how each maps onto the canonical `Dataset` abstraction. It is the authoritative reference for the parser and export adapters in `infrastructure/`, and refines [FR-003](01-functional-requirements.md#1-import), [FR-020…028](01-functional-requirements.md#2-parsing--format-detection), and [FR-260…268](01-functional-requirements.md#14-export). All library choices are locked in [ADR-004](../09-adr/ADR-004-parsing-libraries.md).

## Table of Contents

1. [Format Support Matrix](#1-format-support-matrix)
2. [The `Dataset` Abstraction](#2-the-dataset-abstraction)
3. [The `Parser` and `Exporter` Ports](#3-the-parser-and-exporter-ports)
4. [Format Detection & Encoding](#4-format-detection--encoding)
5. [CSV / TSV](#5-csv--tsv)
6. [XLSX](#6-xlsx)
7. [XLS (Legacy)](#7-xls-legacy)
8. [JSON](#8-json)
9. [JSON Lines](#9-json-lines)
10. [XML](#10-xml)
11. [Round-Trip & Export Fidelity](#11-round-trip--export-fidelity)
12. [Cross-Cutting Edge Cases](#12-cross-cutting-edge-cases)
13. [Open Questions & Future Formats](#13-open-questions--future-formats)

---

## 1. Format Support Matrix

| Format | Ext(s) | Read | Write | Library | Streaming read | Streaming write |
|--------|--------|------|-------|---------|----------------|-----------------|
| CSV | `.csv` | ✅ MVP | ✅ MVP | pandas + **pyarrow** backend; `charset-normalizer` | ✅ chunked | ✅ chunked |
| TSV | `.tsv`, `.tab` | ✅ MVP | ✅ MVP | as CSV (delimiter `\t`) | ✅ chunked | ✅ chunked |
| XLSX | `.xlsx`, `.xlsm` | ✅ MVP | ✅ MVP | **openpyxl** read-only / write-only mode | ✅ row stream | ✅ row stream |
| XLS (legacy) | `.xls` | ✅ MVP | ❌ (export as XLSX/CSV) | **xlrd** | ⚠️ partial (whole-sheet) | n/a |
| JSON | `.json` | ✅ MVP | ✅ MVP | **ijson** (read), stdlib/streamed writer | ✅ event stream | ✅ chunked |
| JSON Lines | `.jsonl`, `.ndjson` | ✅ MVP | ✅ MVP | line-delimited + **ijson** per line | ✅ line stream | ✅ line stream |
| XML | `.xml` | ✅ MVP | ✅ MVP | **lxml** `iterparse` (read), `lxml` incremental writer | ✅ event stream | ✅ chunked |

Legend: ✅ supported, ⚠️ supported with constraints, ❌ not supported (with alternative).

All read paths implement the `Parser` port and stream into a `Dataset`; all write paths implement the `Exporter` port. Format-specific detail is confined to `infrastructure/parsers/` and `infrastructure/exporters/` (see [`../03-engine/09-parsers.md`](../03-engine/09-parsers.md)).

---

## 2. The `Dataset` Abstraction

Every format normalizes onto the canonical, backing-store-agnostic `Dataset` Protocol (defined in [`../02-architecture/02-domain-model.md`](../02-architecture/02-domain-model.md)). The in-memory implementation is **Arrow-backed columnar** ([NFR-011](02-non-functional-requirements.md#3-memory-bounds)); very large files spill/memory-map.

```python
# domain/ (pure; illustrative signature only — not implementation)
class Dataset(Protocol):
    @property
    def columns(self) -> Sequence[ColumnSpec]: ...
    def n_rows(self) -> int: ...                       # may be lazy/estimated mid-stream
    def get(self, row: int, col: int) -> CellValue: ...
    def set(self, row: int, col: int, value: CellValue) -> None: ...  # staging only
    def iter_column(self, col: int) -> Iterator[CellValue]: ...
    def chunks(self, size: int) -> Iterator[DatasetChunk]: ...
```

**Normalization principles (all formats):**

- A `Dataset` is a rectangular table of columns (`ColumnSpec`: name, inferred/declared type) and rows of `CellValue`.
- Inherently non-tabular sources (nested JSON, hierarchical XML) are **flattened deterministically** into columns; the flattening map is recorded in the session so export can attempt the inverse (see [Section 11](#11-round-trip--export-fidelity)).
- Source-fidelity metadata that does not fit the grid (e.g., Excel styles, XML namespaces/attribute origin, JSON path of each column) is preserved as **out-of-band `Dataset` metadata**, not as cell data, so it can inform round-trip export without polluting validation.
- Missing values normalize to a single canonical null `CellValue`; the engine's completeness rules operate on that.

---

## 3. The `Parser` and `Exporter` Ports

```python
# domain/ports.py (illustrative)
class Parser(Protocol):
    def sniff(self, source: SourceRef) -> FormatProbe: ...     # confidence + detected options
    def open(self, source: SourceRef, options: ImportOptions,
             cancel: CancelToken) -> Dataset: ...              # streams into Dataset
    def preview(self, source: SourceRef, options: ImportOptions,
                rows: int) -> Dataset: ...                     # first N rows for the import dialog

class Exporter(Protocol):
    def write(self, dataset: Dataset, target: TargetRef,
              options: ExportOptions, progress: ProgressSink,
              cancel: CancelToken) -> ExportResult: ...        # streams output
```

- Parsers emit progress and honor cooperative cancellation between chunks ([NFR-006](02-non-functional-requirements.md#1-performance)).
- Malformed records are surfaced as parse-level `Issue`s where recoverable, not fatal exceptions ([FR-026](01-functional-requirements.md#2-parsing--format-detection)).
- Unrecoverable problems raise `ParseError` / `UnsupportedFormatError`, caught at the service boundary and shown as plain-language dialogs ([`../02-architecture/07-error-handling-and-logging.md`](../02-architecture/07-error-handling-and-logging.md)).

---

## 4. Format Detection & Encoding

| Concern | Behavior | Reference |
|---------|----------|-----------|
| Format detection | Extension first, then content sniffing (magic bytes / structure probe); user override always available. | [FR-020](01-functional-requirements.md#2-parsing--format-detection) |
| Encoding detection | `charset-normalizer` with confidence; manual override. | [FR-021](01-functional-requirements.md#2-parsing--format-detection) |
| BOM handling | Detect and strip UTF-8/16/32 BOM; remember presence for export. | [Section 12](#12-cross-cutting-edge-cases) |
| Delimiter/dialect | Sniff delimiter, quote, escape, line terminator for delimited text; override. | [FR-022](01-functional-requirements.md#2-parsing--format-detection) |
| Default output encoding | UTF-8 (no BOM unless requested). | [FR-261](01-functional-requirements.md#14-export) |

XLSX/XLS are binary/zip containers — encoding detection does not apply to the container; text within is read per the format's own encoding rules.

---

## 5. CSV / TSV

**Parsing approach & library.** Streaming chunked reader built on pandas with the **pyarrow** engine for speed and Arrow-native columnar output; charset detection via `charset-normalizer`; delimiter/dialect sniffing. TSV is CSV with a tab delimiter.

**Streaming behavior.** Read in row chunks (`chunksize`) directly into Arrow-backed `Dataset` chunks; never loads the whole file. Row count may be estimated while streaming and finalized at EOF. Export streams chunk-by-chunk.

**Edge cases handled.**

| Case | Handling |
|------|----------|
| Encoding / BOM | Detected via `charset-normalizer`; BOM stripped and remembered. |
| Delimiter ambiguity | Sniffed; manual override in import options. |
| Quoting / embedded delimiters / newlines in fields | Honored via dialect (quote char, doubled-quote escaping). |
| Ragged rows (varying column count) | Padded/truncated to header arity; each occurrence surfaced as a parse `Issue` ([FR-026](01-functional-requirements.md#2-parsing--format-detection)). |
| Header presence | Auto-detected; overridable; headerless files get generated column names (`column_1…`). |
| Duplicate / blank header names | Deduplicated deterministically (`name`, `name_2`); blanks named positionally; recorded for export. |
| Leading/trailing whitespace, quotes | Preserved on import (whitespace is a fixable issue, not silently stripped). |
| Mixed line endings (CRLF/LF/CR) | Tolerated on read; export line ending is an option. |
| Locale numerics/dates (`1.234,56`, `dd.mm.yyyy`) | Parsed per locale import options ([NFR-052](02-non-functional-requirements.md#13-internationalization-readiness)); raw text preserved if ambiguous. |

**Limitations.** No multi-table-per-file concept (a CSV is one table). Type inference is sampled and may need user override ([FR-028](01-functional-requirements.md#2-parsing--format-detection)).

**`Dataset` mapping.** Direct and natural: CSV columns → `ColumnSpec`s, rows → rows. The cleanest 1:1 mapping of all formats.

---

## 6. XLSX

**Parsing approach & library.** **openpyxl** in **read-only streaming mode** for import and **write-only streaming mode** for export, to bound memory on large workbooks.

**Streaming behavior.** Rows are streamed from the chosen worksheet(s) into `Dataset` chunks; write-only mode appends rows without holding the full sheet in memory. Each selected sheet maps to one `Dataset` (multi-sheet selection produces one dataset per sheet, or a chosen single sheet — see [FR-024](01-functional-requirements.md#2-parsing--format-detection)).

**Edge cases handled.**

| Case | Handling |
|------|----------|
| Multiple worksheets | Enumerated; user chooses sheet(s). Sheet name recorded in session/export options. |
| Formulas | Read as their **last-computed cached value**, never evaluated ([NFR-025](02-non-functional-requirements.md#7-security)). If only the formula string exists (no cached value), the cell is flagged as an issue. |
| Merged cells | Value attributed to the top-left (anchor) cell; other covered cells become null; merge ranges retained as metadata for export. |
| Data types | Excel typed cells (number/date/bool/text) mapped to `Dataset` types; Excel date serials converted to dates using the workbook's 1900/1904 date system. |
| Styles/number formats | Not part of cell value; retained as out-of-band metadata to inform display and best-effort export. |
| Hidden rows/columns, frozen panes, filters | Data read regardless of visibility; visibility retained as metadata. |
| Header row position | Selectable (e.g., data not starting at row 1); blank leading rows skippable. |
| Charts, images, pivot tables, macros | Ignored for data; not represented in `Dataset` (see Limitations). |
| Very large sheets | Bounded via read-only/write-only streaming ([NFR-010](02-non-functional-requirements.md#3-memory-bounds)). |

**Limitations.** Non-tabular workbook artifacts (charts, images, pivots, VBA macros) are not preserved on export. Cell styling fidelity on export is best-effort, not guaranteed. Formula relationships are not reconstructed — exported XLSX contains values, not formulas.

**`Dataset` mapping.** One sheet → one `Dataset`. Merge ranges, styles, and sheet name held as metadata. Multi-sheet handling documented in [`../03-engine/09-parsers.md`](../03-engine/09-parsers.md).

---

## 7. XLS (Legacy)

**Parsing approach & library.** **xlrd** for the legacy BIFF `.xls` binary format (read-only).

**Streaming behavior.** xlrd materializes a worksheet in memory (no true row streaming for legacy `.xls`); therefore very large `.xls` files are constrained — chunking is applied at the `Dataset` boundary after load. Practical guidance: convert large legacy files to XLSX/CSV.

**Edge cases handled.**

| Case | Handling |
|------|----------|
| Multiple worksheets | Enumerated and selectable as with XLSX. |
| Formulas | Cached values read; not evaluated. |
| Date system (1900/1904) | Honored via the workbook flag. |
| Merged cells | Anchor-cell value; covered cells null. |
| Legacy encodings | Handled by xlrd's codepage interpretation. |

**Limitations.**
- **Read-only.** Export of `.xls` is **not** supported; users export to XLSX or CSV instead ([FR-260](01-functional-requirements.md#14-export)). This is the deliberate behavior, not a defect.
- No streaming for the legacy container — memory scales with sheet size; large `.xls` files may hit the memory ceiling and prompt the user to convert.
- Newer Excel features absent from BIFF are simply not present.

**`Dataset` mapping.** Same sheet-to-`Dataset` model as XLSX, minus write-back.

---

## 8. JSON

**Parsing approach & library.** Streaming via **ijson**, which yields events/records from an array (or a nested record path) without loading the whole document. The user selects/overrides the **record path** (e.g., `$`, `data.items`) for nested documents ([FR-025](01-functional-requirements.md#2-parsing--format-detection)).

**Streaming behavior.** Records stream into `Dataset` chunks as ijson emits them. Export streams records (array elements or lines) incrementally rather than building one giant string.

**Flattening (nested → tabular).**

| Structure | Flattening rule |
|-----------|-----------------|
| Array of flat objects | Each object → row; union of keys → columns. |
| Nested objects | Dotted path keys (`address.city`) become columns; configurable separator. |
| Arrays within a record | Default: JSON-encoded string in one cell; optional explode-to-rows (documented, opt-in) for a chosen array field. |
| Heterogeneous keys across records | Column set = union of keys; absent keys → null. |
| Scalars / mixed types per key | Type inferred per column; conflicts surfaced as type-mismatch issues. |

**Edge cases handled.**

| Case | Handling |
|------|----------|
| Encoding/BOM | UTF-8/16 detected; BOM stripped. |
| Deeply nested / large arrays | Streamed via ijson; record path selectable. |
| Top-level object vs array | Both supported; object-of-records vs array-of-records handled via record path. |
| Numbers (int vs float vs big) | Preserved with type inference; precision-sensitive values retain source text where needed. |
| Null vs missing key | Both normalize to canonical null; distinction retained in metadata if needed for export. |
| Duplicate keys in an object | Last-wins per JSON norms; occurrence noted. |

**Limitations.** Arbitrary deep nesting is lossy when flattened to a single grid; the explode option handles one level/array at a time. Column ordering follows first-seen key order deterministically.

**`Dataset` mapping.** Record → row; flattened key paths → columns. The flattening map (path ↔ column) is stored to drive inverse nesting on export ([Section 11](#11-round-trip--export-fidelity)).

---

## 9. JSON Lines

**Parsing approach & library.** Line-delimited JSON (`.jsonl`/`.ndjson`): one JSON object per line, parsed line-by-line (each line via ijson/stdlib). Naturally streaming and well-suited to large files.

**Streaming behavior.** Read one line → one record → row, chunked into the `Dataset`; export writes one JSON object per line, streamed.

**Edge cases handled.**

| Case | Handling |
|------|----------|
| Blank lines | Skipped; not treated as records. |
| Malformed line | Surfaced as a parse `Issue` for that line; other lines still import ([FR-026](01-functional-requirements.md#2-parsing--format-detection)). |
| Trailing newline / no trailing newline | Both tolerated. |
| Heterogeneous records | Union-of-keys columns, as with JSON. |
| Nested objects per line | Flattened per the JSON rules ([Section 8](#8-json)). |

**Limitations.** Same flattening trade-offs as JSON. JSON Lines is the recommended interchange shape for large JSON exports.

**`Dataset` mapping.** Identical to JSON; the difference is the framing (one object per line vs one array). Export shape (`array` vs `lines`) is a JSON export option ([FR-261](01-functional-requirements.md#14-export)).

---

## 10. XML

**Parsing approach & library.** Streaming via **`lxml.etree.iterparse`**, processing elements incrementally and freeing parsed subtrees to bound memory. The user selects the **record element** (the repeating element that constitutes a row, e.g., `//Invoice`) — analogous to the JSON record path.

**Security.** External entity resolution, DTD loading, and network entity fetches are **disabled** (XXE-safe lxml options) — a hard requirement ([NFR-025](02-non-functional-requirements.md#7-security)).

**Streaming behavior.** Each occurrence of the record element streams into a `Dataset` row; subtree memory is released after extraction. Export writes elements incrementally with an `lxml` incremental serializer.

**Flattening (hierarchical → tabular).**

| Structure | Flattening rule |
|-----------|-----------------|
| Child elements | Become columns by tag path (`/Invoice/Customer/Name`); separator configurable. |
| Attributes | Become columns with a marked path (e.g., `Invoice/@id`); attribute origin retained as metadata. |
| Repeating child elements | Default: concatenated/encoded into one cell; optional explode-to-rows for a chosen repeating child. |
| Mixed content (text + children) | Element text and child elements both mapped; whitespace-only text nodes ignored. |
| Namespaces | Preserved; columns use a documented prefix/namespace mapping; the namespace map is retained for export. |

**Edge cases handled.**

| Case | Handling |
|------|----------|
| Encoding declaration / BOM | Honored from the XML declaration; overridable. |
| Namespaces & prefixes | Resolved and preserved; round-trippable via stored nsmap. |
| Attributes vs elements | Distinguished by path marker; mapping preserved for export ([FR-261](01-functional-requirements.md#14-export)). |
| CDATA sections | Read as text content. |
| Comments / processing instructions | Ignored for data; not represented as cells. |
| Deeply nested / large documents | Streamed via `iterparse` with subtree cleanup. |
| Malformed XML | Recoverable issues surfaced where possible; fatal well-formedness errors raise `ParseError`. |

**Limitations.** A single flat grid cannot losslessly represent arbitrary hierarchy; explode handles one repeating axis at a time. Schema-aware (XSD) validation of XML is out of MVP scope (general schema validation is via the engine's `Schema`, see [`../03-engine/04-schema-validation.md`](../03-engine/04-schema-validation.md)).

**`Dataset` mapping.** Record element → row; element/attribute paths → columns. Namespace map and element-vs-attribute origin retained as metadata to drive structured export.

---

## 11. Round-Trip & Export Fidelity

Export options and the export engine are specified in [`../03-engine/10-export-engine.md`](../03-engine/10-export-engine.md). Fidelity expectations:

| Source → Export | Data fidelity | Structural/style fidelity | Notes |
|-----------------|---------------|---------------------------|-------|
| CSV/TSV → CSV/TSV | High (lossless values) | n/a | Delimiter/encoding/quoting/line-ending configurable; BOM optional. |
| XLSX → XLSX | High (values) | Best-effort (styles/merges via metadata; no charts/macros/formulas) | Exported cells are values, not formulas. |
| XLS → XLSX/CSV | High (values) | n/a (legacy artifacts dropped) | No `.xls` write-back by design. |
| JSON → JSON / JSONL | High | Re-nesting via stored flattening map; exploded arrays may not perfectly re-fold | Shape (array/records/lines) selectable. |
| JSONL → JSONL / JSON | High | As JSON | Recommended for large JSON output. |
| XML → XML | High | Re-nesting + namespaces via stored nsmap & path metadata; attribute vs element preserved | Comments/PIs not regenerated. |
| Any → any (cross-format) | Values preserved; structure adapted to target | Source-only constructs dropped per target capabilities | E.g., XLSX→CSV drops sheets/styles. |

**Round-trip invariants.**
- The **original source file is never mutated** ([FR-004](01-functional-requirements.md#1-import) / [NFR-018](02-non-functional-requirements.md#5-reliability)); export always writes a new target.
- Cell **values** are preserved within the target format's capabilities.
- Format-native non-tabular constructs (Excel charts/macros, XML comments) are explicitly out of scope for preservation and documented as such.
- Optional **change-log export** records every applied fix ([FR-264](01-functional-requirements.md#14-export)).

---

## 12. Cross-Cutting Edge Cases

| Concern | Cross-format behavior |
|---------|----------------------|
| Encoding & BOM | Detected on read (`charset-normalizer` for text formats; XML declaration for XML); export defaults to UTF-8, BOM optional. |
| Null / missing semantics | Single canonical null in `Dataset`; "missing" vs "empty" distinction kept as metadata where the source distinguishes it. |
| Type inference | Sampled per column; user-overridable; conflicts become type-mismatch issues, never silent coercion. |
| Empty file / empty table | Produces a valid empty `Dataset` with a clear notice, not an error. |
| Single-column / single-row files | Supported. |
| Extremely wide files (many columns) | Supported up to the scalability bound ([NFR-008](02-non-functional-requirements.md#2-scalability)). |
| Duplicate/blank column names | Deterministic dedup/positional naming; mapping retained for export. |
| Whitespace & casing artifacts | Preserved on import; addressed only via explicit fixes (determinism, [NFR-062](02-non-functional-requirements.md#16-determinism)). |
| Cancellation mid-parse | Cooperative, between chunks; leaves clean state ([FR-007](01-functional-requirements.md#1-import)). |
| Corrupt/partial files | Recoverable parts imported with parse issues; fatal cases raise typed errors with plain-language dialogs. |

---

## 13. Open Questions & Future Formats

**Open Questions**

- **OQ-FMT-1:** Default JSON/XML array-explode behavior — off by default with opt-in is assumed; confirm in [`../03-engine/09-parsers.md`](../03-engine/09-parsers.md).
- **OQ-FMT-2:** Whether multi-sheet XLSX import yields one combined dataset (with a sheet column) or strictly one dataset per sheet for MVP.
- **OQ-FMT-3:** Memory-ceiling fallback UX for large legacy `.xls` (auto-suggest conversion?).
- **OQ-FMT-4:** Exact dotted-path separator defaults and escaping for keys containing the separator.

**Future formats (roadmap; must not be precluded by MVP design)**

| Format | Likely approach | Priority |
|--------|-----------------|----------|
| Parquet | pyarrow native (already in stack) | Future |
| Apache Arrow / Feather | pyarrow native | Future |
| ODS (OpenDocument Spreadsheet) | dedicated reader behind `Parser` port | Future |
| Fixed-width text | width-spec parser behind `Parser` port | Future |
| Google Sheets / database sources | out-of-core connector plugins (offline guarantee preserved for files) | Future |

All future formats plug in via the `Parser`/`Exporter` ports and the entry-point plugin groups ([`../04-plugins/01-plugin-architecture.md`](../04-plugins/01-plugin-architecture.md), [ADR-003](../09-adr/ADR-003-plugin-entrypoints.md)) without changing the core.
