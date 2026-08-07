# Export Engine

**Document:** 03-engine/10-export-engine.md
**Status:** Draft v1.0
**Last updated:** 2026-06-28
**Related:** [09-parsers.md](09-parsers.md), [08-diff-engine.md](08-diff-engine.md), [06-fix-engine.md](06-fix-engine.md), [../01-requirements/03-supported-formats.md](../01-requirements/03-supported-formats.md), [../02-architecture/06-large-file-streaming.md](../02-architecture/06-large-file-streaming.md), [../02-architecture/11-security-and-privacy.md](../02-architecture/11-security-and-privacy.md), [../02-architecture/09-session-management.md](../02-architecture/09-session-management.md)

## Purpose

The export engine writes a cleaned `Dataset` — with all staged-and-applied fixes materialized — out to CSV/TSV, XLSX, JSON, or XML. It mirrors the parsing subsystem: format detail is confined behind the `Exporter` port in `infrastructure/exporters/`, writes are streamed so arbitrarily large output never buffers in memory, and every write is atomic so a crash never leaves a half-written file. It also produces an optional change-log artifact summarizing what was fixed.

## Table of Contents

1. [Design principles](#1-design-principles)
2. [The `Exporter` port](#2-the-exporter-port)
3. [`ExportOptions` model](#3-exportoptions-model)
4. [Supporting models](#4-supporting-models)
5. [What gets exported: materializing staged fixes](#5-what-gets-exported-materializing-staged-fixes)
6. [Round-trip fidelity](#6-round-trip-fidelity)
7. [Per-format exporters](#7-per-format-exporters)
8. [Per-format option tables](#8-per-format-option-tables)
9. [Streaming writes for large output](#9-streaming-writes-for-large-output)
10. [Atomic write protocol](#10-atomic-write-protocol)
11. [CSV formula-injection-safe output](#11-csv-formula-injection-safe-output)
12. [Change-log export](#12-change-log-export)
13. [Export profiles](#13-export-profiles)
14. [Error handling](#14-error-handling)
15. [Extensibility via exporter plugins](#15-extensibility-via-exporter-plugins)
16. [Testing](#16-testing)
17. [Open questions / Future](#17-open-questions--future)

---

## 1. Design principles

- **Source is never mutated.** Export writes a *new* file. The original import file is read-only for the entire app lifecycle (a core fix-engine guarantee, see [06-fix-engine](06-fix-engine.md)).
- **Streaming first.** Exporters consume `Dataset.chunks(size)` and write incrementally. No whole-output buffering; memory stays bounded for million-row exports (see [large-file-streaming](../02-architecture/06-large-file-streaming.md)).
- **Atomic by default.** Write to a temp file in the destination directory, fsync, then `os.replace()` to the final path. A partial/interrupted export leaves no corrupt target.
- **Deterministic.** Same `Dataset` + same `ExportOptions` → byte-identical output (no AI, ADR-001). This makes golden-file round-trip tests possible.
- **Safe output.** UTF-8 default; CSV formula-injection neutralization on by default; no network; output stays on the local machine.
- **Pure-domain boundary.** `domain/` defines `Exporter` + `ExportOptions`; concrete adapters import pyarrow/pandas, openpyxl (write-only), `csv`, `json`, and `lxml`.

---

## 2. The `Exporter` port

Defined in `domain/ports.py`.

```python
from typing import Protocol, Optional, Callable

ProgressFn = Callable[[int], None]   # 0..100

class Exporter(Protocol):
    format_id: str                   # "csv", "xlsx", "json", "xml"
    display_name: str
    extensions: frozenset[str]
    default_extension: str

    def supports(self, options: "ExportOptions") -> bool:
        """Validate that this exporter can honor the requested options
        (e.g. reject XML without an element mapping). Cheap, no I/O."""

    def export(
        self,
        dataset: "Dataset",
        destination: "DestinationRef",
        options: "ExportOptions",
        *,
        progress: Optional[ProgressFn] = None,
        cancel: Optional["CancellationToken"] = None,
    ) -> "ExportResult":
        """Stream `dataset` to `destination` using an atomic write.
        Emits progress between chunks, honors cancellation, returns stats."""
```

`DestinationRef` abstracts the target so exporters do not hardcode filesystem access and the atomic-write helper is reusable:

```python
class DestinationRef(Protocol):
    path: str
    def open_atomic_binary(self) -> "AtomicWriter": ...   # see §10
```

### Export flow

```
ExportService(dataset, options)
        │  resolve exporter via ExporterRegistry[options.format_id]
        │  exporter.supports(options)  ──► raises if unsatisfiable
        ▼
QThread worker: exporter.export(dataset, dest, options, progress, cancel)
        │   for chunk in dataset.chunks(opts.chunk_rows):
        │       cancel.raise_if_cancelled()
        │       transform + write chunk to AtomicWriter
        │       progress(rows_written / total)
        ▼
AtomicWriter.commit()  (fsync + os.replace)
        ▼
ExportResult(path, stats)   +   optional change-log file
```

---

## 3. `ExportOptions` model

Frozen, serializable (stored in export profiles and the `Session`'s "last export settings").

```python
@dataclass(frozen=True)
class ExportOptions:
    # --- common ---
    format_id: str                          # "csv" | "tsv" | "xlsx" | "json" | "xml"
    encoding: str = "utf-8"                 # default UTF-8 (no BOM unless requested)
    write_bom: bool = False                 # UTF-8 BOM (helps legacy Excel open CSV)
    chunk_rows: int = 50_000
    include_columns: Optional[tuple[str, ...]] = None   # None => all, in dataset order
    column_order: Optional[tuple[str, ...]] = None      # explicit reorder
    null_repr: str = ""                     # how nulls render (format-dependent default)
    date_format: Optional[str] = None       # strftime; None => ISO 8601
    overwrite: bool = False                 # refuse to clobber unless True
    emit_change_log: bool = False           # write the change-log sidecar (§12)
    change_log_format: ChangeLogFormat = ChangeLogFormat.CSV  # CSV | JSON | MARKDOWN

    # --- delimited (CSV/TSV) ---
    delimiter: str = ","                    # "\t" for TSV
    quoting: Quoting = Quoting.MINIMAL      # MINIMAL | ALL | NONNUMERIC | NONE
    quote_char: str = '"'
    line_terminator: str = "\r\n"           # RFC 4180 default
    include_header: bool = True
    sanitize_formulas: FormulaSafety = FormulaSafety.PREFIX_QUOTE  # see §11

    # --- spreadsheet (XLSX) ---
    sheet_name: str = "Sheet1"
    freeze_header: bool = True
    autofit_columns: bool = False           # approximate width from sampled values
    number_formats: tuple[ColumnFormat, ...] = ()   # per-column Excel number formats

    # --- JSON ---
    json_shape: JsonShape = JsonShape.RECORDS  # RECORDS | LINES | NESTED
    indent: Optional[int] = 2               # None => compact; ignored for LINES
    nest_separator: str = "."               # for NESTED: split dotted columns back into objects
    json_ensure_ascii: bool = False

    # --- XML ---
    root_element: str = "rows"
    record_element: str = "row"
    column_mapping: tuple[XmlFieldMapping, ...] = ()  # column -> element|attribute (§8)
    xml_declaration: bool = True
    pretty_print: bool = True
    namespace: Optional[str] = None         # default namespace URI for the document
```

Supporting enums/records: `Quoting`, `FormulaSafety`, `JsonShape`, `ChangeLogFormat`, `ColumnFormat(column, excel_format)`, `XmlFieldMapping(column, target_kind, target_name)` where `target_kind ∈ {ELEMENT, ATTRIBUTE, TEXT}`. All live in `domain/`.

---

## 4. Supporting models

```python
@dataclass
class ExportResult:
    path: str
    stats: ExportStats
    change_log_path: Optional[str]          # set if emit_change_log

@dataclass(frozen=True)
class ExportStats:
    rows_written: int
    columns_written: int
    bytes_written: int
    elapsed_seconds: float
    sanitized_cells: int                    # formula-injection cells neutralized
```

**Progress** is `rows_written / dataset.n_rows() * 100`. XLSX write-only mode and CSV/JSON/XML all expose total rows from the `Dataset`, so progress is determinate; if `n_rows()` is unknown (rare, fully-streamed source), progress is `-1`.

---

## 5. What gets exported: materializing staged fixes

The export engine exports the **current logical state of the `Dataset`**, i.e. the original parsed data with all *applied* `FixCommand`s materialized. Key points:

- **Staging vs applied.** Fixes live in an in-memory staging layer; only **Applied** fixes are part of the dataset state (see [06-fix-engine](06-fix-engine.md)). Export reads the post-apply values via `Dataset.get`/`chunks` — it does not re-run rules or fixers.
- **Pending (un-applied) staged edits.** Export refuses to silently drop them: the `ExportService` checks for uncommitted staging and prompts the user to Apply or Discard first (configurable; default = warn). This keeps the exported file unambiguous.
- **Undo state.** Because fixes are reversible commands, exporting at any point reflects exactly the current undo/redo position — exporting after an undo writes the reverted values.
- **Column/row selection.** `include_columns`/`column_order` shape the output without touching dataset state; filtered-out rows (if the user exports a filtered view) are a documented option resolved by the service before handing chunks to the exporter.

---

## 6. Round-trip fidelity

The engine aims for faithful, lossless export within each format's expressive limits, and records anything it cannot preserve.

- **Provenance reuse.** `ParseResult.effective_options` from import ([09-parsers](09-parsers.md)) seeds export defaults so "export back to the same shape" is one click: same delimiter, encoding, sheet name, header presence, and column order are pre-filled.
- **Type preservation.** Typed columns export with type-appropriate rendering: ISO dates, un-quoted numerics (CSV `NONNUMERIC` keeps strings quoted), native Excel number/date cells in XLSX, JSON numbers/booleans/null (not strings), XML text with optional `xsi:type` hints (future).
- **Lossy-format warnings.** Converting a typed dataset to CSV (all text) or flattening nested data is allowed but flagged. Cross-format conversions (e.g. XML → CSV) drop structure that the target cannot hold; the engine emits a WARNING and notes it in the change-log header.
- **Golden round-trip tests.** `parse(file) → export → parse` must reproduce the dataset for same-format round-trips (see [§16](#16-testing)).

---

## 7. Per-format exporters

All in `infrastructure/exporters/`, registered via `@register` (and exposed as the `importdoctor.exporters` entry-point group).

| Format | `format_id` | Library | Streaming mechanism |
|---|---|---|---|
| CSV / TSV | `csv` / `tsv` | stdlib `csv` (default) / pyarrow `write_csv` per batch | Write header, then per-chunk rows |
| Excel | `xlsx` | openpyxl **write-only** (`WriteOnlyWorksheet`) | `ws.append(row)` per row; workbook streamed to zip |
| JSON / JSONL | `json` | stdlib `json` (per-record encoding) | RECORDS: bracket + comma-joined records; LINES: one object per line; NESTED: rebuild objects from dotted columns |
| XML | `xml` | `lxml` incremental (`xmlfile`) | Stream root open → per-record element → root close |

### 7.1 CSV / TSV
- Default writer is stdlib `csv.writer` (precise quoting control + formula sanitization hook). pyarrow `write_csv` is an optional fast path for purely-typed data without sanitization.
- Header row written first (unless `include_header=False`), then chunks. Quoting per `Quoting`; line terminator RFC 4180 `\r\n` by default. UTF-8, optional BOM for legacy-Excel friendliness.

### 7.2 XLSX (openpyxl write-only)
- `Workbook(write_only=True)` creates a `WriteOnlyWorksheet`; rows are appended and flushed to the underlying zip stream so the full sheet is never held in memory.
- One sheet named `sheet_name`; optional frozen header row; optional per-column Excel number formats (`number_formats`) and approximate column autofit (sampled, since write-only cannot measure rendered text). Excel's row limit (1,048,576) is checked; overflow → typed error suggesting CSV or multi-sheet (future).
- Typed values written natively (numbers, dates, booleans) so Excel sees real types, not text.

### 7.3 JSON / JSONL
- `RECORDS`: a single JSON array of objects, streamed (manual `[`, comma-separated `json.dumps(record)` per row, `]`) so the array is never built in memory; `indent` pretty-prints.
- `LINES` (JSONL/NDJSON): one compact JSON object per line — the natural streaming shape.
- `NESTED`: dotted column names (`address.city`) are split on `nest_separator` to rebuild nested objects/arrays, inverting the parser's flattening for true round-trip.
- Nulls become JSON `null` (not `null_repr`); types preserved.

### 7.4 XML (lxml incremental)
- `lxml.etree.xmlfile` writes incrementally: optional declaration, optional default `namespace`, open `root_element`, then one `record_element` per row, then close root — constant memory.
- `column_mapping` controls whether each column becomes a child **element**, an **attribute** on the record element, or the record's **text**. Unmapped columns default to child elements named after the (XML-name-sanitized) column. Pretty-print optional.
- Values XML-escaped; invalid XML name characters in column names are sanitized deterministically (recorded in the change-log/notes).

---

## 8. Per-format option tables

### CSV / TSV

| Option | Type | Default | Notes |
|---|---|---|---|
| `delimiter` | str | `,` (`\t` for TSV) | Field separator |
| `quoting` | enum | `MINIMAL` | MINIMAL/ALL/NONNUMERIC/NONE |
| `quote_char` | str | `"` | |
| `line_terminator` | str | `\r\n` | RFC 4180 |
| `include_header` | bool | `true` | Write header row |
| `encoding` / `write_bom` | str/bool | `utf-8` / `false` | BOM aids legacy Excel |
| `null_repr` | str | `""` | Empty field for nulls |
| `sanitize_formulas` | enum | `PREFIX_QUOTE` | Formula-injection safety (§11) |

### XLSX

| Option | Type | Default | Notes |
|---|---|---|---|
| `sheet_name` | str | `Sheet1` | |
| `freeze_header` | bool | `true` | Freeze top row |
| `autofit_columns` | bool | `false` | Approximate widths |
| `number_formats` | list | `()` | Per-column Excel format codes |
| `date_format` | str | ISO | Applied to date/datetime columns |
| `include_header` | bool | `true` | |

### JSON

| Option | Type | Default | Notes |
|---|---|---|---|
| `json_shape` | enum | `RECORDS` | RECORDS array / LINES (NDJSON) / NESTED |
| `indent` | int? | `2` | None = compact; ignored for LINES |
| `nest_separator` | str | `.` | Rebuild nested objects (NESTED) |
| `json_ensure_ascii` | bool | `false` | Escape non-ASCII |
| `date_format` | str | ISO 8601 | |

### XML

| Option | Type | Default | Notes |
|---|---|---|---|
| `root_element` | str | `rows` | Document root |
| `record_element` | str | `row` | Per-row element |
| `column_mapping` | list | `()` | column → ELEMENT/ATTRIBUTE/TEXT + name |
| `namespace` | str? | None | Default namespace URI |
| `xml_declaration` | bool | `true` | Emit `<?xml ...?>` |
| `pretty_print` | bool | `true` | Indented output |

---

## 9. Streaming writes for large output

- Exporters pull `Dataset.chunks(options.chunk_rows)` (Arrow `RecordBatch`es) and write each chunk before requesting the next, so peak memory ≈ one chunk + the writer's small buffer, independent of total size.
- The destination stream is buffered and periodically flushed; `progress` is emitted per chunk and `cancel.raise_if_cancelled()` is checked between chunks, matching the cooperative-cancellation model of the parsing/validation workers (see [concurrency-and-threading](../02-architecture/05-concurrency-and-threading.md)).
- openpyxl write-only and lxml `xmlfile` are both append/flush APIs, so XLSX and XML are genuinely streamed (no full DOM/workbook in memory). JSON RECORDS/LINES stream record-by-record; CSV streams row-by-row.
- Meets the performance target: export ~1M rows / ~500MB with bounded memory and no UI freeze (work is on a `QThread`).

---

## 10. Atomic write protocol

To guarantee no partial/corrupt output:

```
AtomicWriter(final_path):
    tmp = final_path.dir / (".importdoctor-" + uuid + ".tmp")
    open tmp for writing (binary)
    --- exporter writes all bytes to tmp ---
    flush(); os.fsync(tmp.fileno())
    close(tmp)
    if exists(final_path) and not options.overwrite: raise ExportError(exists)
    os.replace(tmp, final_path)        # atomic on same filesystem
    fsync(parent dir) where supported
    on any error / cancellation: close + unlink(tmp); final_path untouched
```

- Temp file is created **in the destination directory** so `os.replace` is a same-filesystem atomic rename (cross-device rename is not atomic).
- On cancellation or exception, the temp file is removed; the original target (if any) is never touched.
- The same `AtomicWriter` underpins session autosave/crash-recovery writes (see [crash-recovery](../02-architecture/08-crash-recovery.md)) — one audited atomic-write implementation.

---

## 11. CSV formula-injection-safe output

CSV/TSV (and XLSX text cells) can carry **formula-injection** payloads: a cell whose text begins with `=`, `+`, `-`, `@`, or a leading tab/CR (`\t`, `\r`) is interpreted as a formula by Excel/LibreOffice/Sheets when the exported file is opened, enabling data exfiltration or command execution. Because Import Doctor's audience routinely opens exported files in Excel, output is sanitized by default.

`sanitize_formulas` (`FormulaSafety`):

| Mode | Behavior |
|---|---|
| `PREFIX_QUOTE` (default) | Prefix a leading `'` (single quote) to any risky cell so the spreadsheet treats it as text |
| `PREFIX_TAB` | Prefix a TAB (alternative neutralization) |
| `ESCAPE` | Wrap value and force quoting so the leading character is inert |
| `NONE` | No sanitization (explicit opt-out; logged + warned) |

**Plain numbers are exempt.** A value that is entirely a number — optional sign, digits, optional decimal part (`-150.00`, `+42`, `-0.5`) — is read by Excel/LibreOffice/Sheets *as a number*, never as a formula, so neutralizing it serves no security purpose and actively corrupts the data: an accounting export came back with `'-150.00`, which no downstream system will read as −150. Such values are written through unchanged in every mode and are not counted in `sanitized_cells`.

**Values that cannot execute are exempt too.** A leading `+` or `-` followed only by digits, spaces, brackets, dots and dashes — the shape of an international telephone number, `+44 20 7946 0958` — contains no function name, no cell reference and no DDE pipe. There is no formula for a spreadsheet to run, so neutralizing it protects nobody while corrupting the single most common `+`-prefixed value in CRM and HR data. Round-tripping a contact export through the product returned every phone number with a leading apostrophe.

The exemptions are deliberately narrow, and every published injection payload still falls outside them because each needs a letter, a `!` or a `|`: `=cmd|' /C calc'!A0`, `+cmd|' /C calc'!A0`, `-2+3+cmd|…`, `@SUM(1+9)*cmd|…`. Values beginning `=`, `@`, tab or carriage return are neutralized unconditionally. Thousands separators are not accepted by the numeric exemption, so `-1,000.00` is still neutralized; run the number-cleanup fixer first if a numeric export is wanted.

- On **import**, such content is preserved verbatim (parsers never alter it — see [09-parsers §11](09-parsers.md)); neutralization happens only at export, the trust boundary where the file may be opened by a spreadsheet app.
- `ExportStats.sanitized_cells` counts neutralized cells; the change-log notes the policy used. This is part of the product's security posture (see [security-and-privacy](../02-architecture/11-security-and-privacy.md)).

---

## 12. Change-log export

When `emit_change_log=True`, the engine writes a sidecar artifact summarizing every fix that was applied to produce the exported file. The data comes from the applied-fix journal (the `FixCommand` history) and the structured changeset computed by the diff engine (see [08-diff-engine](08-diff-engine.md)) — not a text diff.

Contents per change: `row`, `column`, `rule_id`, `fix_label`, `old_value`, `new_value`, `severity`, `timestamp`. Plus a header summary: source file, export file, totals by rule/severity, health-score before/after, formula-sanitization count, and any lossy-conversion warnings.

`change_log_format` (`ChangeLogFormat`):

| Format | Output |
|---|---|
| `CSV` | Tabular change list — easy to file/audit |
| `JSON` | Structured (header + array of changes) — machine-readable |
| `MARKDOWN` | Human-readable report with summary tables |

The change-log is written via the same atomic-write protocol, named alongside the export (e.g. `cleaned.csv` → `cleaned.changelog.csv`), and its path is returned in `ExportResult.change_log_path`.

---

## 13. Export profiles

An **export profile** is a saved, named `ExportOptions` (optionally bundled with column selection/order). It lets the target users (accounting/HR/ERP) re-apply a standardized output shape — e.g. "SAP upload CSV: semicolon, no header, UTF-8, formula-safe" — across many files.

- Stored as JSON via the `ConfigStore`/profile store; listed in the Export dialog; one can be marked default.
- Profiles are independent of source format (you can import XLSX and export via a CSV profile).
- The `Session` records the **last used** export options so re-export is one click; named profiles are the reusable, cross-session form.
- Profiles are versioned with a schema-version field for forward compatibility; unknown fields are preserved on load.

---

## 14. Error handling

Typed exceptions (`ExportError`, `UnsupportedFormatError`, `ValidationError`), caught at the service boundary, surfaced as plain-language dialogs (detail to the log).

| Condition | Behavior |
|---|---|
| Target exists, `overwrite=False` | `ExportError(exists)` — dialog offers overwrite/rename |
| Destination not writable / disk full | `ExportError(io)`; temp file cleaned up; original untouched |
| Options unsatisfiable for format (e.g. XML missing mapping) | `supports()` fails → `ValidationError` before any I/O |
| Row/size cap exceeded (XLSX 1,048,576 rows) | `ExportError(limit)` suggesting CSV |
| Uncommitted staged fixes present | Warn/prompt to Apply or Discard (configurable) |
| Cancellation mid-write | Temp file removed; `OperationCancelled`; no output file |
| Lossy cross-format conversion | Non-fatal WARNING + change-log note; export proceeds |
| Encoding cannot represent a value | Per policy: replace + WARNING, or fail — default warn with `errors="strict"` surfaced |

---

## 15. Extensibility via exporter plugins

- **Discovery.** Third-party exporters register in the `importdoctor.exporters` entry-point group; built-ins use the same `@register` path (no privileged core API). See [plugin-architecture](../04-plugins/01-plugin-architecture.md).
- **Contract.** Implement the `Exporter` Protocol (`format_id`, `extensions`, `supports`, `export`) and use the public `AtomicWriter` + `Dataset.chunks` from the Plugin SDK ([plugin-sdk](../04-plugins/02-plugin-sdk.md)) so streaming + atomicity are inherited for free.
- **Isolation & permissions.** Exporter failures are contained as `PluginError`/`ExportError`; manifests declare filesystem needs; network stays denied by default (offline guarantee). See [plugin-lifecycle-and-security](../04-plugins/03-plugin-lifecycle-and-security.md).

```python
@register(group="exporters")
class ParquetExporter:
    format_id = "parquet"
    display_name = "Apache Parquet"
    extensions = frozenset({"parquet"})
    default_extension = "parquet"
    def supports(self, options): ...
    def export(self, dataset, destination, options, *, progress=None, cancel=None): ...
```

---

## 16. Testing

- **Golden-file round-trip** per format: `parse(dirty) → fix → export → parse(exported)` must equal the expected clean `Dataset`; byte-level golden output files guard determinism.
- **Atomicity tests**: inject a failure/cancellation mid-write and assert the target is absent/unchanged and no `.tmp` leaks.
- **Formula-injection tests**: cells starting `= + - @ \t \r` are neutralized per mode; `NONE` opt-out verified; `sanitized_cells` count asserted.
- **Streaming/memory tests**: export 1M rows under a memory ceiling with progress + cancellation.
- **Change-log tests**: applied-fix journal → expected CSV/JSON/Markdown change-log; before/after health-score recorded.
- **Fake ports**: service tests use an in-memory `Exporter` and an in-memory `DestinationRef`.

---

## 17. Open questions / Future

- **Multi-sheet XLSX export** (split by column value or by row cap) — current model is single sheet.
- **Additional formats via plugins**: Parquet, ODS, fixed-width, SQL `INSERT` scripts, clipboard/HTML table.
- **Streaming compression** (`.csv.gz`, `.jsonl.gz`) as a write option.
- **XML schema-aware export** (emit against a user-provided XSD with `xsi:type` hints).
- **Selective export of only changed rows** (export the diff, not the whole dataset) for delta workflows.
- **Locale-aware numeric/date rendering profiles** mirroring the import-side locale profiles.
```
