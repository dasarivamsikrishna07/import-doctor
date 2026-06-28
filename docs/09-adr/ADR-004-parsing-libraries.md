# ADR-004: Parsing & Format Libraries

**Status:** Accepted
**Date:** 2026-06-28
**Related:** [ADR-002-hexagonal-architecture.md](ADR-002-hexagonal-architecture.md), [ADR-005-threading-model.md](ADR-005-threading-model.md), [../03-engine/09-parsers.md](../03-engine/09-parsers.md), [../03-engine/10-export-engine.md](../03-engine/10-export-engine.md), [../02-architecture/06-large-file-streaming.md](../02-architecture/06-large-file-streaming.md), [../01-requirements/03-supported-formats.md](../01-requirements/03-supported-formats.md), [../08-delivery/01-packaging-and-distribution.md](../08-delivery/01-packaging-and-distribution.md)

## Context

Import Doctor must import and export **CSV/TSV, Excel (XLSX and legacy XLS), JSON (incl. JSON
Lines), and XML**, and must do so:

- **at scale** — open + validate ~1M rows / ~500MB without freezing the UI and with **bounded
  memory** ([../07-quality/02-performance-and-benchmarks.md](../07-quality/02-performance-and-benchmarks.md));
- **via streaming** — never load a whole large file into memory unnecessarily
  ([../02-architecture/06-large-file-streaming.md](../02-architecture/06-large-file-streaming.md));
- **behind the `Parser`/`Exporter` ports** so format specifics stay in
  `infrastructure/parsers/` and never leak into the pure domain
  ([ADR-002](ADR-002-hexagonal-architecture.md));
- **bundled cleanly** into a PyInstaller artifact
  ([../08-delivery/01-packaging-and-distribution.md](../08-delivery/01-packaging-and-distribution.md)).

We must pick mature, well-maintained libraries per format and a common in-memory representation
for the `Dataset`.

## Decision

**Adopt the following libraries, each confined to infrastructure adapters implementing the domain
ports, with streaming as the default I/O strategy.**

### In-memory representation

The `Dataset` (a domain `Protocol`) is backed by **Apache Arrow columnar storage via `pyarrow`**
for compact, fast, columnar in-memory data; **pandas** is used where convenient for tabular
operations, sitting on the Arrow backend. The Arrow backing is hidden behind the `Dataset`
Protocol so the domain never imports pyarrow/pandas ([ADR-002](ADR-002-hexagonal-architecture.md)).

### Per-format libraries

| Format | Library | Mode / strategy |
|--------|---------|-----------------|
| **CSV / TSV** | **pandas + pyarrow** backend | Streaming, **chunked** reader; charset detection via **`charset-normalizer`**; dialect/delimiter sniffing |
| **XLSX** | **`openpyxl`** | **read-only / write-only streaming** mode for large files (avoids loading the whole workbook) |
| **XLS (legacy)** | **`xlrd`** | Legacy binary `.xls` only; small-file path |
| **JSON / JSON Lines** | **`ijson`** | Streaming parse of arrays-of-records without loading the whole file; JSON Lines supported |
| **XML** | **`lxml`** (`etree.iterparse`) | Streaming, incremental parse; clears processed elements to bound memory |
| **Integrity (license/update)** | `cryptography` | Not a parser, but bundled alongside (signature verification) — see [../08-delivery/03-licensing.md](../08-delivery/03-licensing.md) |

### Streaming contract

- Every parser implements the `Parser` port and **streams** source data into a `Dataset` in
  **chunks** (`Dataset.chunks(size)`), cooperating with the cancellation token and emitting
  progress ([ADR-005](ADR-005-threading-model.md)).
- Exporters implement the `Exporter` port and **stream output** (openpyxl write-only, chunked CSV,
  incremental JSON/XML) for large results ([../03-engine/10-export-engine.md](../03-engine/10-export-engine.md)).
- Charset detection (`charset-normalizer`) and dialect sniffing happen in the CSV adapter only.
- Very large files use spill / memory-mapping; the UI uses row-window virtualization.

### Packaging note

All of these have native/compiled components or data files (pyarrow C++ libs, lxml's
libxml2/libxslt, ijson's optional `yajl2_c` backend, charset-normalizer's mypyc module,
cryptography's OpenSSL backend). They require explicit collection / hidden imports in the
PyInstaller spec — see
[../08-delivery/01-packaging-and-distribution.md §6](../08-delivery/01-packaging-and-distribution.md).
If `ijson`'s C backend isn't bundled, it transparently falls back to the slower pure-Python
backend (acceptable; logged).

## Consequences

**Positive**

- **Performance & memory:** Arrow/pyarrow columnar storage + chunked pandas reading hit the
  1M-row/500MB target with bounded memory; openpyxl/lxml/ijson streaming modes avoid whole-file
  loads.
- **Maturity & coverage:** each library is the de-facto standard for its format, with broad
  real-world edge-case coverage (encodings, dialects, legacy Excel, namespaced XML, big JSON).
- **Clean isolation:** all specifics live in `infrastructure/parsers/` behind ports; the domain
  and application layers depend only on `Dataset`/`Parser`/`Exporter`
  ([ADR-002](ADR-002-hexagonal-architecture.md)).
- **Robustness:** typed `ParseError`/`UnsupportedFormatError` surfaced as plain-language dialogs
  ([../02-architecture/07-error-handling-and-logging.md](../02-architecture/07-error-handling-and-logging.md)).

**Negative / trade-offs**

- **Artifact size:** pyarrow (+ numpy/pandas) and Qt dominate the bundle (hundreds of MB);
  mitigated by pruning unused pyarrow components and Qt modules
  ([../08-delivery/01-packaging-and-distribution.md §6](../08-delivery/01-packaging-and-distribution.md)).
- **Packaging complexity:** several native deps need hidden imports / dynamic-lib collection.
- **Multiple Excel paths:** `openpyxl` (xlsx) + `xlrd` (xls) means two code paths; acceptable
  because legacy `.xls` is still common among target users (accountants/ERP).
- **pandas/pyarrow coupling in infrastructure:** heavy, but quarantined to adapters by design.

**Neutral**

- Third-party plugins may add **additional** parsers/exporters for other formats via the same
  `Parser`/`Exporter` ports and entry points ([ADR-003](ADR-003-plugin-entrypoints.md)) without
  changing this decision.

## Alternatives considered

| Alternative | For | Why not chosen (now) |
|-------------|-----|----------------------|
| **Polars** (instead of pandas/pyarrow) | CSV + columnar | Excellent performance and Arrow-native; however pandas has broader ecosystem familiarity, more battle-tested edge handling, and easier integration with existing tabular code. Polars is **reconsiderable later** as a `Dataset` backend since the Protocol hides it. Kept as a watch item. |
| **`fastexcel`** (Rust/calamine-based XLSX reader) | XLSX speed | Promising and fast, but younger; openpyxl's read-only/write-only streaming is mature and covers read **and** write (we need export too). Revisit for read-heavy XLSX perf. |
| **stdlib `csv` only** | CSV | Pure-Python, slow on large files, no Arrow/columnar benefits; insufficient for the perf target. Used conceptually for dialect sniffing logic. |
| **stdlib `json` / `json.load`** | JSON | Loads entire document into memory — fails the streaming/large-file requirement. `ijson` chosen for streaming. |
| **`xml.etree.ElementTree` (stdlib)** | XML | `iterparse` exists but lxml is faster, more robust (namespaces, XPath, recovery) and has better incremental memory control. |
| **`pandas.read_excel` default engine** | XLSX | Loads whole sheet into memory; we need openpyxl's explicit streaming modes for large workbooks. |
| **DuckDB as the in-memory engine** | tabular + SQL | Powerful, but adds a large dependency and a SQL paradigm beyond current needs; Arrow already gives columnar performance. Possible Future for query features. |
| **`calamine`/`python-calamine`** | XLS + XLSX read | Fast unified reader; younger and read-only. Watch item; xlrd/openpyxl chosen for maturity + write support. |

This ADR is a **locked decision**; library substitutions (e.g., Polars/fastexcel/calamine) may be
revisited as `Dataset`-backend or adapter-internal changes **without** affecting the ports.
