# Parsing Subsystem

**Document:** 03-engine/09-parsers.md
**Status:** Draft v1.0
**Last updated:** 2026-06-28
**Related:** [../01-requirements/03-supported-formats.md](../01-requirements/03-supported-formats.md), [../02-architecture/06-large-file-streaming.md](../02-architecture/06-large-file-streaming.md), [../02-architecture/02-domain-model.md](../02-architecture/02-domain-model.md), [../02-architecture/11-security-and-privacy.md](../02-architecture/11-security-and-privacy.md), [10-export-engine.md](10-export-engine.md), [../09-adr/ADR-004-parsing-libraries.md](../09-adr/ADR-004-parsing-libraries.md)

## Purpose

The parsing subsystem turns a heterogeneous source file (CSV/TSV, XLSX, XLS, JSON/JSONL, XML) into the application's single tabular abstraction, the `Dataset`, without loading the whole file into memory. It owns format/encoding/dialect auto-detection, streaming ingestion, and typed error reporting. All format-specific knowledge lives behind the `Parser` port in `infrastructure/parsers/`; the rest of the application sees only `Dataset` and `Issue`.

## Table of Contents

1. [Design principles](#1-design-principles)
2. [The `Parser` port](#2-the-parser-port)
3. [`ParseOptions` model](#3-parseoptions-model)
4. [Supporting models](#4-supporting-models-sniffresult-parseresult-progress)
5. [Auto-detection pipeline](#5-auto-detection-pipeline)
6. [Mapping a source into a `Dataset` / chunks](#6-mapping-a-source-into-a-dataset--chunks)
7. [Per-format parser adapters](#7-per-format-parser-adapters)
8. [Type inference](#8-type-inference)
9. [Error handling](#9-error-handling)
10. [Edge cases by format](#10-edge-cases-by-format)
11. [Security considerations](#11-security-considerations)
12. [Extensibility via parser plugins](#12-extensibility-via-parser-plugins)
13. [Testing](#13-testing)
14. [Open questions / Future](#14-open-questions--future)

---

## 1. Design principles

- **Streaming first.** Every parser reads incrementally and yields row chunks. A file is never fully buffered unless it is provably small (under the in-memory threshold; see [large-file-streaming](../02-architecture/06-large-file-streaming.md)). The `Dataset` produced is Arrow-backed and columnar.
- **Detection is separable from parsing.** `sniff()` is a cheap, bounded-read probe that returns a confidence-scored `SniffResult`. `parse()` consumes the (possibly user-overridden) `ParseOptions` derived from it.
- **No silent data loss.** Anything the parser cannot represent faithfully (a malformed row, a coerced type, a skipped sheet) is surfaced as a structured parse-time `Issue` or a typed `ParseError`, never swallowed.
- **Pure-domain boundary.** `domain/` defines the `Parser` Protocol and the data models only. Concrete adapters in `infrastructure/parsers/` import the heavy libraries (pyarrow, pandas, openpyxl, xlrd, ijson, lxml). The domain imports none of them.
- **Cooperative cancellation + progress.** Parsing runs on a `QThread` worker (see [concurrency-and-threading](../02-architecture/05-concurrency-and-threading.md)). The parser accepts a cancellation token and a progress callback, both checked/emitted between chunks.

---

## 2. The `Parser` port

> **Implemented contract (2026-06-28, "hybrid" decision).** The shipped `domain/ports.py`
> `Parser` keeps the lean, **sink-based** form: `format_id` (property), `can_parse(path: str)`,
> `sniff(path) -> SniffResult`, and `parse(path, options, sink: DatasetSink, token, on_progress)
> -> ParseResult`. `SniffResult`/`ParseResult`/`ParseStats` (this section's models) are
> implemented; `ParseOptions` is grown incrementally (CSV/TSV fields shipped). `SourceRef`,
> `display_name`/`extensions`, and the full rich `ParseOptions` below remain as the target and
> are added as later formats need them. The conceptual lifecycle and detection design in this
> document are otherwise authoritative.

Defined in `domain/ports.py`. Pure Python, no third-party imports.

```python
from typing import Protocol, Iterable, Iterator, BinaryIO, Callable, Optional

ProgressFn = Callable[[int], None]          # 0..100 percent (or -1 = indeterminate)

class CancellationToken(Protocol):
    def is_cancelled(self) -> bool: ...
    def raise_if_cancelled(self) -> None: ...  # raises OperationCancelled

class Parser(Protocol):
    """A format adapter. One instance per registered format family."""

    #: stable identifier, e.g. "csv", "xlsx", "json"
    format_id: str
    #: human label, e.g. "Comma-Separated Values"
    display_name: str
    #: lowercased extensions WITHOUT dot, e.g. {"csv", "tsv", "txt"}
    extensions: frozenset[str]

    def can_parse(self, source: "SourceRef") -> bool:
        """Fast structural gate: extension + magic-byte/shape check.
        Cheap, no full read. Used to filter candidate parsers."""

    def sniff(self, source: "SourceRef") -> "SniffResult":
        """Bounded probe (reads <= sniff_budget_bytes). Returns detected
        options + confidence. MUST NOT raise on malformed content;
        encode uncertainty in the confidence score instead."""

    def parse(
        self,
        source: "SourceRef",
        options: "ParseOptions",
        *,
        progress: Optional[ProgressFn] = None,
        cancel: Optional[CancellationToken] = None,
    ) -> "ParseResult":
        """Stream the source into a Dataset. Emits progress between chunks,
        honors cancellation, and collects non-fatal problems as Issues on
        the returned ParseResult. Raises a typed ParseError only on fatal,
        unrecoverable conditions."""
```

`SourceRef` abstracts where the bytes come from (file path, memory-mapped region, or an open stream) so parsers do not hardcode filesystem access:

```python
class SourceRef(Protocol):
    path: Optional[str]            # None for in-memory/stream sources
    size_bytes: Optional[int]      # None if not seekable/known
    def open_binary(self) -> BinaryIO: ...   # fresh stream each call
    def open_text(self, encoding: str, *, errors: str = "strict") -> "TextIO": ...
```

### Lifecycle of a parse

```
ParserRegistry.candidates(source)        # can_parse() filter, ordered by priority
        │
        ▼
chosen.sniff(source)  ──►  SniffResult (format, encoding, dialect, header, types, confidence)
        │
        ▼   (UI may show/let user override these in an Import dialog)
ParseOptions  (sniffed ⊕ user overrides)
        │
        ▼
chosen.parse(source, options, progress, cancel)
        │   yields chunks ─► builds Arrow-backed Dataset
        ▼
ParseResult(dataset, issues, stats, effective_options)
```

---

## 3. `ParseOptions` model

A frozen, serializable value object (persisted into the `Session` and into import profiles). Fields are nullable where "auto" is meaningful; resolved values are echoed back in `ParseResult.effective_options`.

```python
@dataclass(frozen=True)
class ParseOptions:
    # --- common ---
    format_id: Optional[str] = None        # None => auto via registry
    encoding: Optional[str] = None          # None => auto (charset-normalizer)
    chunk_rows: int = 50_000                # rows per Dataset chunk
    sample_rows: int = 1_000                # rows used for type inference
    type_inference: bool = True
    on_bad_row: BadRowPolicy = BadRowPolicy.RECORD_ISSUE  # SKIP | RECORD_ISSUE | FAIL
    trim_whitespace: bool = False
    treat_as_text_columns: tuple[str, ...] = ()   # force columns to stay strings

    # --- delimited (CSV/TSV) ---
    delimiter: Optional[str] = None         # None => sniff
    quote_char: str = '"'
    escape_char: Optional[str] = None
    doublequote: bool = True
    has_header: Optional[bool] = None       # None => sniff
    header_row_index: int = 0               # 0-based row holding headers
    skip_rows: int = 0                      # leading rows to ignore (preamble)
    skip_blank_lines: bool = True
    null_tokens: tuple[str, ...] = ("", "NA", "N/A", "null", "NULL")
    line_terminator: Optional[str] = None   # None => auto (\n, \r\n, \r)
    comment_prefix: Optional[str] = None    # e.g. "#"

    # --- spreadsheets (XLSX/XLS) ---
    sheet: Optional[str | int] = None       # name or 0-based index; None => first visible
    cell_value_mode: CellValueMode = CellValueMode.COMPUTED  # COMPUTED | FORMULA
    use_excel_dates: bool = True            # convert serial dates to datetime
    merged_cell_policy: MergedCellPolicy = MergedCellPolicy.PROPAGATE  # PROPAGATE|TOPLEFT_ONLY

    # --- JSON / JSONL ---
    json_mode: JsonMode = JsonMode.AUTO     # AUTO | ARRAY | LINES | OBJECT_MAP
    record_path: Optional[str] = None       # ijson path to record array, e.g. "data.items.item"
    flatten: bool = True                    # flatten nested objects to dotted columns
    flatten_separator: str = "."
    array_handling: ArrayHandling = ArrayHandling.JSON_STRING  # JSON_STRING|FIRST|EXPLODE

    # --- XML ---
    record_element: Optional[str] = None    # repeating element = one row; None => infer
    namespace_aware: bool = True
    attributes_as_columns: bool = True
    attribute_prefix: str = "@"
    text_column_name: str = "#text"
    xml_resolve_entities: bool = False      # SECURITY: default OFF (see §11)
```

Supporting enums: `BadRowPolicy`, `CellValueMode`, `MergedCellPolicy`, `JsonMode`, `ArrayHandling`. All live in `domain/` and are stable plugin-facing types.

---

## 4. Supporting models: `SniffResult`, `ParseResult`, progress

```python
@dataclass(frozen=True)
class SniffResult:
    format_id: str
    confidence: float                  # 0.0..1.0
    options: ParseOptions              # best-guess options to seed the import dialog
    detected_encoding: Optional[str]
    encoding_confidence: float
    sample_preview: list[list[str]]    # first N rows for the UI preview grid
    notes: list[str]                   # human hints, e.g. "delimiter ';' detected"

@dataclass
class ParseResult:
    dataset: Dataset
    issues: list[Issue]                # non-fatal parse issues (bad rows, coercions...)
    effective_options: ParseOptions    # exactly what was used (auto values resolved)
    stats: ParseStats                  # rows_read, rows_skipped, bytes_read, elapsed, ...

@dataclass(frozen=True)
class ParseStats:
    rows_emitted: int
    rows_skipped: int
    columns: int
    bytes_read: int
    encoding_used: str
    truncated: bool                    # True if a row/memory cap stopped the read
```

**Progress semantics.** When `source.size_bytes` is known and the format is byte-streamable (CSV, JSON, XML), progress is `bytes_read / size_bytes * 100`. For spreadsheets, where total row count is known up-front from sheet dimensions, progress is `rows_done / total_rows`. When neither is known (a non-seekable stream), the parser emits `-1` (indeterminate) and the UI shows a busy indicator.

---

## 5. Auto-detection pipeline

Detection runs in `sniff()` and is layered; each layer is independently overridable by the user in the Import dialog.

### 5.1 Format detection

1. **Extension hint** — map file extension to candidate `format_id`s.
2. **Magic bytes / structural probe** (authoritative over extension):
   - `PK\x03\x04` → ZIP container → XLSX (verify `[Content_Types].xml` + `xl/workbook.xml`).
   - `\xD0\xCF\x11\xE0` (OLE2 CFB) → legacy XLS.
   - Leading `{` or `[` (after BOM/whitespace) → JSON; one JSON value per line → JSONL.
   - Leading `<?xml` or `<` → XML.
   - Otherwise, printable text with consistent delimiter cadence → CSV/TSV.
3. **Confidence** combines extension agreement + structural certainty. Ties resolved by registry priority. A low-confidence result still parses but the UI surfaces the alternatives.

### 5.2 Encoding / BOM detection (text formats)

- Inspect BOM first: `UTF-8` (`EF BB BF`), `UTF-16 LE/BE`, `UTF-32`. A detected BOM is authoritative and is **stripped** from the first field.
- No BOM → `charset-normalizer` over a bounded sample (default 256 KiB) yields the best encoding + confidence. UTF-8 is preferred on ties.
- Result stored as `SniffResult.detected_encoding`; user can override. Decoding errors during the full parse follow `on_bad_row` semantics and `errors=` policy.

### 5.3 Delimiter / dialect sniffing (CSV/TSV)

- Evaluate candidate delimiters `, ; \t |` over the sample by **column-count consistency** across rows (the delimiter that yields the most stable, >1 field count wins), respecting quoting.
- Detect `quote_char`, `doublequote` vs `escape_char`, and `line_terminator`.
- Detect a leading **preamble** (e.g. report titles before the table) by finding the first run of rows with a stable column count → sets `skip_rows`.

### 5.4 Header detection

- Heuristic: compare the candidate header row to the body. A header is likely when row 0 is all-text/non-null and distinct from inferred body types, has no duplicate-looking numeric values, and field names are unique-ish.
- If detection is ambiguous, default `has_header=True` for delimited/spreadsheet (most common for the target users) but flag it in `SniffResult.notes`.
- Duplicate or empty header names are de-duplicated deterministically (`name`, `name_2`, ... ; empty → `column_3`) and a parse `Issue` records the rename.

### 5.5 Type detection — see [§8](#8-type-inference).

---

## 6. Mapping a source into a `Dataset` / chunks

Every parser produces the same shape regardless of format:

```
source bytes ──► parser-native iterator ──► normalized row records
            ──► batched into chunk_rows ──► Arrow RecordBatch
            ──► appended to ArrowDataset (the Dataset backing store)
```

- **Columns.** The parser establishes the column set and order once (from header, sheet header row, or union of JSON/XML keys discovered in the sample). Late-appearing keys (irregular JSON/XML) are reconciled per [§10](#10-edge-cases-by-format).
- **Chunks.** Rows are grouped into Arrow `RecordBatch`es of `chunk_rows`. These map 1:1 to `Dataset.chunks(size)`, which the rule engine consumes for per-chunk rules and the UI consumes for row-window virtualization.
- **Cell identity.** Each cell has a stable `(row_index, column)` location used by `Issue.location`, the staging layer, and the diff engine — so parse-time issues and later validation issues share one coordinate space.
- **Provenance.** `ParseResult.effective_options` + `ParseStats` are stored on the `Session` so a parse is fully reproducible and a later export can preserve round-trip fidelity (see [10-export-engine](10-export-engine.md)).

The `Dataset` Protocol (from [domain-model](../02-architecture/02-domain-model.md)) that parsers build into:

```python
class Dataset(Protocol):
    columns: list[ColumnMeta]
    def n_rows(self) -> int: ...
    def get(self, row: int, col: int) -> object: ...
    def set(self, row: int, col: int, value: object) -> None: ...   # staging only
    def iter_column(self, col: int) -> Iterator[object]: ...
    def chunks(self, size: int) -> Iterator["Chunk"]: ...
```

Parsers use an `ArrowDatasetBuilder` helper (infrastructure) that accumulates `RecordBatch`es and, past the memory threshold, spills to a memory-mapped Arrow IPC file.

---

## 7. Per-format parser adapters

All adapters live in `infrastructure/parsers/` and register via `@register` into the `ParserRegistry` (and are also exposed as the `importdoctor.parsers` entry-point group for third parties).

### 7.1 Format → library → strategy summary

| Format | `format_id` | Extensions | Library | Streaming strategy |
|---|---|---|---|---|
| CSV / TSV | `csv` | csv, tsv, txt, tab | pyarrow (`pyarrow.csv`) primary; pandas `read_csv(chunksize=...)` fallback; `charset-normalizer` for encoding | Block/chunk streaming reader |
| Excel (modern) | `xlsx` | xlsx, xlsm | openpyxl read-only | Row-by-row generator over `ws.iter_rows()` |
| Excel (legacy) | `xls` | xls | xlrd | Sequential row read (whole sheet structure parsed; rows streamed out) |
| JSON / JSONL | `json` | json, jsonl, ndjson | ijson (+ stdlib for JSONL line framing) | Event-driven incremental parse |
| XML | `xml` | xml | lxml `iterparse` | Element-streaming with subtree clearing |

### 7.2 CSV / TSV adapter

- **Primary path: pyarrow.** `pyarrow.csv.open_csv()` with `ReadOptions` (block size, encoding, skip rows), `ParseOptions` (delimiter, quote/escape, newlines-in-values), `ConvertOptions` (null tokens, column types, type inference toggle). It yields `RecordBatch`es directly into the `Dataset` — the fastest, lowest-overhead path and the default for well-formed UTF-8 files.
- **Fallback path: pandas.** When pyarrow rejects ragged/permissive input or when per-row error recovery is required (`on_bad_row=RECORD_ISSUE/SKIP`), fall back to `pandas.read_csv(..., chunksize=chunk_rows, dtype=..., on_bad_lines=callback)`. The callback converts a bad line into a parse `Issue` with its byte/row location.
- **Encoding.** Decoded via the detected/overridden encoding; pyarrow path uses its `encoding` option, pandas path opens a decoded text stream. BOM stripped.
- **Dialect.** Delimiter, quoting, escaping, and line terminator come from `ParseOptions` (sniffed or user-set).
- **Preamble/comments.** `skip_rows` and `comment_prefix` drop non-table lines before header parsing.

### 7.3 XLSX adapter (openpyxl read-only)

- Open with `load_workbook(filename, read_only=True, data_only=(cell_value_mode==COMPUTED))`. Read-only mode uses a streaming reader that does not hold the whole worksheet object graph.
- **Sheet selection** via `ParseOptions.sheet` (name or index); default = first **visible** sheet. The available sheet list (with hidden flags and dimensions) is reported in `SniffResult.notes` for the UI sheet picker.
- **Values vs formulas.** `data_only=True` returns the last cached computed value; `data_only=False` (i.e. `cell_value_mode=FORMULA`) returns the formula string. If `COMPUTED` is requested but the workbook was never opened by Excel (no cached values), affected cells come back `None` and a parse `Issue` warns that formulas were not evaluated (the engine does not evaluate formulas).
- **Dates.** Excel serial dates/times are converted to `datetime`/`date` when `use_excel_dates=True` (openpyxl exposes this via number-format detection).
- **Header.** `header_row_index` (within the sheet, after `skip_rows`) defines column names; same de-dup rules as CSV.
- **Merged cells.** See [§10](#10-edge-cases-by-format).

### 7.4 XLS adapter (xlrd)

- Legacy `.xls` (BIFF) via `xlrd.open_workbook(..., on_demand=True)`. (Modern xlrd no longer reads xlsx — that is the openpyxl path.)
- Whole-sheet structure is parsed by xlrd; rows are then **streamed out** in `chunk_rows` batches into the `Dataset`. For the very large legacy files that exist in practice (xls is capped at 65,536 rows / 256 columns by the format), this is bounded.
- Cell types mapped from xlrd cell-type codes (empty, text, number, date, boolean, error). Date cells converted using the workbook `datemode`. Error cells (`#REF!`, etc.) become null + a parse `Issue`.

### 7.5 JSON / JSONL adapter (ijson)

- **Array of records** (`json_mode=ARRAY` or AUTO-detected): `ijson.items(stream, record_path or "item")` yields one object per record without materializing the array. `record_path` lets the user target a nested array (e.g. `"data.results.item"`).
- **JSON Lines** (`LINES`): frame the stream by newline, parse each line as an independent JSON value. Robust to one bad line (recorded as an `Issue`, line skipped/failed per policy).
- **Single object map** (`OBJECT_MAP`): an object whose values are records; keys become an id column.
- **Flattening.** Nested objects are flattened to dotted column names (`flatten_separator`). Arrays handled per `array_handling`: serialized to a JSON string (default), first element only, or `EXPLODE` (one output row per array element, parent fields repeated).
- **Schema reconciliation.** The column set is the union of keys seen; the sample pass establishes initial order and types, later-discovered keys are appended and back-filled with null (see [§10](#10-edge-cases-by-format)).

### 7.6 XML adapter (lxml iterparse)

- `etree.iterparse(stream, events=("end",), tag=record_element, ...)` streams one row per `record_element`. After each record is consumed, the element and its already-processed siblings are cleared (`elem.clear()` + drop preceding siblings) to keep memory flat.
- **Record element inference.** If `record_element` is `None`, sniff the most frequent repeating child under the root and propose it (shown in `SniffResult.notes`).
- **Columns** are derived from child elements and (when `attributes_as_columns`) attributes (prefixed by `attribute_prefix`). Mixed text becomes `text_column_name`.
- **Namespaces.** With `namespace_aware=True`, tags are Clark-notation (`{uri}local`) internally and mapped to friendly `prefix:local` column names using the document's namespace map; reported in notes.
- **Security.** The parser is configured against XXE/entity-expansion attacks — see [§11](#11-security-considerations).

---

## 8. Type inference

- Inference runs on `sample_rows` per column, then is validated against the stream (a value that contradicts the inferred type triggers a *coercion* `Issue`, not a crash).
- **Precedence** (first that matches the whole sample wins): boolean → integer → float/decimal → date → datetime → string. Currency/percent/thousands-separated numerics are recognized and normalized when unambiguous; otherwise left as string with an `Issue` hint (the rule engine, not the parser, decides if that is a defect).
- **Null tokens** from `ParseOptions.null_tokens` map to null before inference.
- `treat_as_text_columns` and `type_inference=False` force columns to string — important for IDs with leading zeros, ZIP codes, phone numbers, and SAP/material numbers (a top concern for the finance/HR/ERP audience).
- For spreadsheets, the source already carries types (number/date/bool/text); inference is only applied to text columns. Excel's float-only numeric model means integers are recovered when a column is wholly integral.
- Detected types populate `ColumnMeta.inferred_type` and seed schema inference ([04-schema-validation](04-schema-validation.md)).

---

## 9. Error handling

Typed exceptions from `domain/errors.py`, caught at the service boundary and rendered as plain-language dialogs (full detail to the log; see [error-handling-and-logging](../02-architecture/07-error-handling-and-logging.md)).

| Condition | Behavior |
|---|---|
| Unknown/unsupported format | `UnsupportedFormatError` (fatal) — offer "open as CSV/text" |
| Encoding cannot be determined / decode fails (strict) | `ParseError(encoding)`; dialog offers encoding picker and re-parse |
| Malformed row (wrong field count, unterminated quote) | Per `on_bad_row`: `FAIL` → `ParseError`; `RECORD_ISSUE` → parse `Issue` + null-pad; `SKIP` → drop + count in stats |
| Corrupt container (zip/OLE/json/xml) | `ParseError(corrupt)` with the offset/line where parsing broke |
| Empty file / empty sheet | Non-fatal: empty `Dataset` + INFO `Issue` |
| Missing requested sheet / record path | `ParseError(not_found)` listing available sheets/paths |
| Memory/row cap reached | Stop, mark `ParseStats.truncated=True`, WARNING `Issue` — partial dataset still usable |
| Cancellation | `OperationCancelled` raised cooperatively between chunks; no partial Dataset returned |
| Type coercion conflict | Non-fatal coercion `Issue` at the cell location |

**Principle:** fatal errors abort the parse and yield no `Dataset`; everything recoverable becomes an `Issue` on a usable `ParseResult`, because the product's job is to *show and fix* dirty data, not to refuse it.

---

## 10. Edge cases by format

**CSV / TSV**
- Quoted fields containing the delimiter, quotes (doubled `""` or escaped), and **embedded newlines** — preserved (pyarrow `newlines_in_values=True`; pandas honors quoting).
- Ragged rows (varying field counts) — null-padded / truncated per policy with an `Issue`.
- Leading preamble / trailing totals rows — `skip_rows` / blank-line handling; trailing summary rows surface as type-coercion issues for the user to triage.
- Mixed line endings, no trailing newline, stray BOM mid-file, NUL bytes — handled or reported.
- Numbers with leading zeros / scientific notation / locale decimal commas — preserved as text unless unambiguous.

**XLSX / XLS**
- **Merged cells**: `PROPAGATE` copies the top-left value across the merged range (best for tabular use); `TOPLEFT_ONLY` keeps the value top-left, others null. An `Issue` notes the merge.
- **Formulas**: not evaluated; either cached computed value (`COMPUTED`) or formula text (`FORMULA`). Missing cache → null + warning.
- Hidden sheets/rows/columns — included but flagged; sheet picker shows hidden state.
- Multiple header rows / merged header banners — `header_row_index` + `skip_rows`; multi-row headers are an open question ([§14](#14-open-questions--future)).
- Error values (`#DIV/0!`, `#N/A`, `#REF!`) → null + `Issue`.
- Very wide sheets, blank leading rows/columns, inconsistent column counts across rows.
- Date/number formats, 1900 vs 1904 epoch (xls `datemode`), text-stored-as-number and number-stored-as-text.

**JSON / JSONL**
- Nested objects (flatten) and arrays (`JSON_STRING` / `FIRST` / `EXPLODE`).
- **Irregular records** — missing keys (null-filled), extra keys (column appended + back-filled), heterogeneous value types per key (column kept as string with coercion issues).
- Deeply nested target arrays addressed via `record_path`.
- Top-level scalar / NDJSON vs array auto-detection; trailing commas / comments (non-standard) → line `Issue`.
- Huge single-line JSON — handled by ijson's incremental parser (no full load).
- Duplicate keys within an object — last-wins + `Issue`.

**XML**
- **Namespaces** (default + prefixed), attributes vs child elements, mixed content (text + children), repeated child elements (multi-valued → array handling like JSON), CDATA, comments/PIs (ignored), `xml:lang`.
- Inconsistent record shapes (same reconciliation as JSON).
- Entities & DOCTYPE — see security ([§11](#11-security-considerations)).
- Very deep nesting beyond the record element — flattened with dotted paths.

---

## 11. Security considerations

The offline/privacy guarantee and untrusted-input handling are product-level commitments (see [security-and-privacy](../02-architecture/11-security-and-privacy.md)). Parser-specific hardening:

- **XML (lxml).** Configure a hardened parser: `resolve_entities=False`, `no_network=True`, `dtd_validation=False`, `load_dtd=False`, `huge_tree=False`. This blocks **XXE** (external entity / file/SSRF reads), **billion-laughs** entity-expansion bombs, and external DTD fetches. Internal entity resolution is enabled only if the user explicitly sets `xml_resolve_entities=True` (and even then, network/file URIs stay blocked).
- **ZIP/XLSX (openpyxl).** Guard against **zip bombs**: enforce caps on uncompressed size and compression ratio while streaming the worksheet parts; abort with `ParseError` past the threshold.
- **JSON (ijson).** Bound nesting depth and total size; ijson's streaming model already prevents whole-file memory blowups.
- **CSV.** Inputs are *data*, never executed. Formula-injection content (cells starting `= + - @`) is preserved verbatim on import and only neutralized on **export** (see [10-export-engine §formula-safe](10-export-engine.md)).
- **No network.** No parser performs network I/O; entity/DTD/schema fetching is disabled everywhere. This is enforced as part of the offline guarantee.
- **Resource bounds.** Per-parse caps on bytes, rows, columns, and time, all cancellable.

---

## 12. Extensibility via parser plugins

- **Discovery.** Third-party parsers are Python entry points in the `importdoctor.parsers` group (see [plugin-architecture](../04-plugins/01-plugin-architecture.md)). Built-ins use the same `@register` decorator path, so there is no privileged core API.
- **Contract.** A plugin parser implements the `Parser` Protocol exactly (`format_id`, `extensions`, `can_parse`, `sniff`, `parse`) and builds into the `Dataset` via the public `ArrowDatasetBuilder` from the Plugin SDK ([plugin-sdk](../04-plugins/02-plugin-sdk.md)).
- **Registration & priority.** `ParserRegistry` orders candidates by declared priority; a plugin may claim a new extension or out-prioritize a built-in for an existing one. Conflicts are resolved deterministically and logged.
- **Isolation.** A plugin parser that raises during `sniff`/`parse` is contained — the failure becomes a `PluginError`/`ParseError` surfaced to the user; it cannot crash the app or other parsers (see [plugin-lifecycle-and-security](../04-plugins/03-plugin-lifecycle-and-security.md)).
- **Permissions.** Plugin manifests declare filesystem/network needs; the core denies network by default, preserving the offline guarantee even for third-party parsers.

```python
@register(group="parsers")
class MyFixedWidthParser:
    format_id = "fixedwidth"
    display_name = "Fixed-Width Text"
    extensions = frozenset({"fwf", "txt"})
    def can_parse(self, source): ...
    def sniff(self, source): ...
    def parse(self, source, options, *, progress=None, cancel=None): ...
```

---

## 13. Testing

- **Golden-file regression** per format: a dirty input fixture → expected `Dataset` + expected parse `Issue`s + `effective_options` (mirrors the export golden tests in [10-export-engine](10-export-engine.md) for round-trip).
- **Sniffer unit tests** for encoding/BOM, delimiter, header, and format detection across a fixture matrix (locales, encodings, dialects).
- **Edge-case corpus**: embedded newlines, ragged rows, merged cells, formula cells, irregular JSON, XML namespaces, XXE/zip-bomb/billion-laughs **security** fixtures (must be blocked, not parsed).
- **Streaming/memory tests**: parse a synthetic 1M-row / ~500MB file with a bounded memory ceiling and assert chunked progress + cancellation.
- **Fake ports**: service-level tests use an in-memory `Parser` to keep the application layer independent of real libraries.

---

## 14. Open questions / Future

- **Multi-row / hierarchical headers** in spreadsheets (banner + sub-headers) — current model is a single header row; a header-range concept is a candidate enhancement.
- **Formula evaluation** is explicitly out of scope (no embedded spreadsheet engine); revisit only if user demand is strong.
- **Additional formats** via plugins: Parquet, ODS, fixed-width, Google Sheets export, PDF tables.
- **Locale-aware numeric/date parsing** profiles (decimal comma, dd/mm/yyyy) as a saved import-profile dimension.
- **Schema-on-read**: applying a user `Schema`'s declared types during parse instead of inference, to skip a second pass.
```
