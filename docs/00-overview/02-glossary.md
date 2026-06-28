# Glossary

**Document:** 00-overview/02-glossary.md
**Status:** Draft v1.0
**Last updated:** 2026-06-28
**Related:** [01-product-vision.md](01-product-vision.md), [03-personas-and-use-cases.md](03-personas-and-use-cases.md), [../02-architecture/02-domain-model.md](../02-architecture/02-domain-model.md), [../06-development/03-data-models-and-interfaces.md](../06-development/03-data-models-and-interfaces.md)

## Purpose

This is the canonical, alphabetized vocabulary for the entire Import Doctor specification suite. Terms are defined precisely and consistently; all other documents use these exact names. Where a term maps to a concrete type, port, or service, the definition links to the document that specifies it in full. When in doubt about what a word means in these specs, this document is authoritative.

## How to read this glossary

- **Canonical names** (e.g., `Dataset`, `Issue`, `FixCommand`) are domain types or ports and are written in code font.
- **(Port)** marks an interface defined in `domain/ports.py`; **(Type)** marks a domain data type; **(Service)** marks an application-layer service.
- Entries are alphabetized. Cross-references use *italics* for other glossary terms.

---

## A

**Accuracy**
A data-quality dimension in the *Health Score*: the degree to which values correctly represent the real-world entity (e.g., a valid, in-range amount). One of the weighted dimensions alongside *Completeness*, *Validity*, *Uniqueness*, *Consistency*, and *Timeliness*. See [../03-engine/05-health-score.md](../03-engine/05-health-score.md).

**Action History**
A UI panel that renders the *undo/redo* stacks as a linear list of applied *fix commands*, allowing the user to review every change and jump to a previous state. Backed by the *FixService* command stacks. See [../03-engine/07-undo-redo.md](../03-engine/07-undo-redo.md).

**Adapter**
A concrete implementation, living in `infrastructure/`, of a *port* defined in `domain/`. Adapters contain all the heavy, format- or platform-specific detail (pandas, openpyxl, Qt `QSettings`, the filesystem) that the pure core is forbidden to touch. The term comes from the *Hexagonal* (Ports & Adapters) architecture.

**API version (`api_version`)**
A field in a plugin's *manifest* declaring which version of the *Plugin SDK* interface contract the plugin was built against. The *plugin lifecycle* checks this for compatibility before loading. See [../04-plugins/02-plugin-sdk.md](../04-plugins/02-plugin-sdk.md).

**Application layer**
The `application/` package: the *services* that orchestrate use cases (validate, fix, export, manage sessions) by coordinating *domain* logic and *ports*. It depends inward on `domain/` and is depended on by `ui/`. See [../02-architecture/03-application-services.md](../02-architecture/03-application-services.md).

**Autosave**
The periodic, atomic flush of the *session* and *applied-fix journal* to a file in the user-data directory, enabling *crash recovery*. Written on a timer and on each committed transaction using a temp-file-plus-rename pattern. See [../02-architecture/08-crash-recovery.md](../02-architecture/08-crash-recovery.md).

**Auto-fix**
Applying the *fixer* paired with a single *issue* to repair that one occurrence. Contrast with *bulk-fix* and *Fix All*. See [../03-engine/06-fix-engine.md](../03-engine/06-fix-engine.md).

**Auto-update**
The product's only optional network operation: a check against a signed static JSON manifest on a CDN for a newer version, with signed download and verify-then-apply-on-next-launch. User-controllable and disablable; preserves the offline guarantee. See [../08-delivery/02-auto-update.md](../08-delivery/02-auto-update.md).

## B

**Blocking**
In *fuzzy duplicate detection*, the technique of partitioning rows into candidate buckets (blocks) using a normalized key so that expensive similarity comparisons run only within a block, not across the whole dataset. See [../03-engine/03-duplicate-detection.md](../03-engine/03-duplicate-detection.md).

**Bulk-fix**
Applying one *fixer* across **all** *issues* matching the same *rule* (or selection) as a single, undoable *transaction*. Always preceded by an affected-count confirmation and a *preview*. See [../03-engine/06-fix-engine.md](../03-engine/06-fix-engine.md).

## C

**Cancellation token**
A cooperative cancellation mechanism checked between *chunks* by *workers*, allowing a long-running parse/validate/fix/export task to be stopped promptly without forcefully killing a thread. Owned and signaled via the *TaskManager*. See [../02-architecture/05-concurrency-and-threading.md](../02-architecture/05-concurrency-and-threading.md).

**Changeset**
The structured, computed result of the *diff engine*: a description of which cells, rows, and values changed between two states (e.g., before/after a fix), used to drive the *diff viewer*. It is a structural diff, not a text diff. See [../03-engine/08-diff-engine.md](../03-engine/08-diff-engine.md).

**Charset detection**
Automatic detection of a text file's character encoding (via `charset-normalizer`) so that bytes are decoded correctly and *encoding* defects (mojibake, BOM, non-UTF-8) are handled. Part of the CSV/TSV *parser*. See [../03-engine/09-parsers.md](../03-engine/09-parsers.md).

**Chunk**
A bounded slice of rows (`Dataset.chunks(size)`) processed at a time so that large files are never fully loaded into memory unnecessarily. The unit of *streaming*, *cancellation* checking, and incremental progress. See [../02-architecture/06-large-file-streaming.md](../02-architecture/06-large-file-streaming.md).

**Command palette**
A keyboard-driven (Ctrl+Shift+P) searchable list of all application commands. In scope as a UI capability. See [../05-ui-ux/04-keyboard-shortcuts.md](../05-ui-ux/04-keyboard-shortcuts.md).

**Command pattern**
The design pattern underlying every *fix*: an action is encapsulated as an object with `apply()` and `revert()`, enabling *undo/redo*, *staging*, and grouped *transactions*. See *FixCommand* and [../03-engine/07-undo-redo.md](../03-engine/07-undo-redo.md).

**Completeness**
A *Health Score* dimension measuring the presence of required data (no missing mandatory columns or empty required cells). See [../03-engine/05-health-score.md](../03-engine/05-health-score.md).

**Composition root**
`main.py` — the single module that knows all concrete types. It builds the *registry*, wires *dependency injection* via constructor injection (no DI framework — a manual container/factory), creates the main window, and runs the Qt event loop. The only place where the inward dependency rule is allowed to see the whole graph. See [../02-architecture/04-dependency-injection.md](../02-architecture/04-dependency-injection.md).

**ConfigStore** (Port)
The `domain/` port for typed configuration access, implemented by a `QSettings`-backed *adapter*. Stores window geometry, theme, recent files/sessions, last export settings, enabled plugins, and shortcuts. See [../02-architecture/10-configuration.md](../02-architecture/10-configuration.md).

**Consistency**
A *Health Score* dimension measuring internal coherence of the data (e.g., uniform units within a column, header names matching the *schema*, consistent formats). See [../03-engine/05-health-score.md](../03-engine/05-health-score.md).

**Constructor injection**
The dependency-injection style used throughout: a component receives its collaborators (ports) as constructor arguments rather than constructing or locating them itself. Wired only in the *composition root*.

**Crash recovery**
The capability to restore a *session* after an abnormal exit, using *write-ahead journaling* and *autosave*. On restart the app offers to restore the recovered session. See [../02-architecture/08-crash-recovery.md](../02-architecture/08-crash-recovery.md).

## D

**Dataset** (Port / Type)
The core tabular abstraction (a Protocol): `columns`, `n_rows()`, `get(row, col)` / `set(row, col)`, `iter_column()`, `chunks(size)`. It hides the backing store (Arrow-backed columnar memory, memory-map, or spill) from the core so that *rules*, *fixers*, and *services* work against a uniform interface regardless of source format. See [../02-architecture/02-domain-model.md](../02-architecture/02-domain-model.md).

**Dependency injection (DI)**
Supplying a component's dependencies from outside rather than having it create them, enabling the strict inward dependency rule and testability with fake *ports*. Done via *constructor injection* and wired in the *composition root* without a DI framework. See [../02-architecture/04-dependency-injection.md](../02-architecture/04-dependency-injection.md).

**Dependency rule**
The core constraint of *Hexagonal* architecture: dependencies point **inward only** (`ui/` → `application/` → `domain/`; `infrastructure/` implements `domain/` ports and depends inward). The `domain/` package imports nothing heavy (no Qt, no pandas, no I/O). Enforced by an *import-lint* test in CI.

**Diff engine** (Service)
The application-layer component that computes a structured *changeset* between two dataset states. It powers the *diff viewer* and the *preview*. See [../03-engine/08-diff-engine.md](../03-engine/08-diff-engine.md).

**Diff viewer**
The UI that renders a *changeset* as a side-by-side before/after grid with changed cells highlighted (color-coded by fix type), synced scrolling, and row- and value-level diff. See [../05-ui-ux/06-diff-viewer-ui.md](../05-ui-ux/06-diff-viewer-ui.md).

**Dialect / delimiter sniffing**
Automatic detection of a CSV/TSV file's delimiter, quoting, and line-terminator conventions during parsing. Part of the CSV *parser*. See [../03-engine/09-parsers.md](../03-engine/09-parsers.md).

**Dimension (data-quality dimension)**
One of the six weighted axes of the *Health Score*: *Completeness*, *Validity*, *Uniqueness*, *Consistency*, *Accuracy*, *Timeliness*. See [../03-engine/05-health-score.md](../03-engine/05-health-score.md).

**Domain layer**
The `domain/` package: pure, type-hinted Python containing the core *types* (`Dataset`, `Issue`, `Fix`, etc.), *ports*, and rule/fix logic. Imports nothing heavy — no Qt, pandas, I/O, file, or network. The innermost ring of the architecture. See [../02-architecture/02-domain-model.md](../02-architecture/02-domain-model.md).

**Duplicate group**
The output unit of *duplicate detection*: a cluster of rows judged to be the same entity, with a representative row and a confidence score. Produced by exact (composite-key hashing) or fuzzy (blocking + similarity) detection. See [../03-engine/03-duplicate-detection.md](../03-engine/03-duplicate-detection.md).

## E

**Encoding**
The character encoding of a text file (UTF-8, UTF-16, legacy ANSI, etc.). Mismatches cause mojibake and import failures; handled via *charset detection* on input and a default of UTF-8 on output. See [../03-engine/09-parsers.md](../03-engine/09-parsers.md), [../03-engine/10-export-engine.md](../03-engine/10-export-engine.md).

**Entry point**
A Python packaging mechanism (`importlib.metadata.entry_points`) used to discover third-party *plugins*. Import Doctor reads the groups `importdoctor.rules`, `importdoctor.fixers`, `importdoctor.parsers`, `importdoctor.exporters`, and `importdoctor.schemas`. See [../04-plugins/01-plugin-architecture.md](../04-plugins/01-plugin-architecture.md) and [../09-adr/ADR-003-plugin-entrypoints.md](../09-adr/ADR-003-plugin-entrypoints.md).

**ERROR**
The highest *Severity* level: a defect that will likely cause an import to fail or data to be wrong, requiring attention. See *Severity*.

**Exporter** (Port)
The `domain/` port for writing a *Dataset* to an output format (CSV/TSV/XLSX/JSON/XML) with options; implemented by *adapters* in `infrastructure/`. See [../03-engine/10-export-engine.md](../03-engine/10-export-engine.md).

**Export profile**
A saved, reusable set of export options (format, delimiter, encoding, sheet name, JSON shape, XML mapping). See [../03-engine/10-export-engine.md](../03-engine/10-export-engine.md).

## F

**Fix / FixCommand** (Type)
A reversible change to the *Dataset*, implemented with the *command pattern*: `old_value`, `new_value`, `label`, `apply()`, `revert()`. Fixes apply to the *staging* layer, are tracked on the *undo/redo* stacks, and never mutate the source file. "Fix" is used loosely for the change; `FixCommand` is the concrete type. See [../03-engine/06-fix-engine.md](../03-engine/06-fix-engine.md).

**Fix All**
A higher-level operation that applies suggested *fixers* across all (or many) detected *issues* at once, each as part of an undoable *transaction*, after a *preview* and affected-count confirmation. See [../03-engine/06-fix-engine.md](../03-engine/06-fix-engine.md).

**Fix engine**
The subsystem (centered on *FixService*) that performs *auto-fix*, *bulk-fix*, and *Fix All*, manages *staging* (Apply vs Discard), and produces *previews*. See [../03-engine/06-fix-engine.md](../03-engine/06-fix-engine.md).

**Fixer** (Port)
The `domain/` port for a repairer paired to a *rule* by `rule_id`; given an *issue*, it produces the *FixCommand(s)* that resolve it. See [../03-engine/01-rule-engine.md](../03-engine/01-rule-engine.md).

**FixService** (Service)
The application service that owns the *undo* and *redo* stacks, applies *fix commands* to *staging*, groups *bulk* operations into single *transactions*, and exposes the *Action History*. See [../03-engine/07-undo-redo.md](../03-engine/07-undo-redo.md).

**Fuzzy duplicate detection**
Detection of near-duplicate rows using normalized *blocking* plus a configurable similarity measure (e.g., token-based, Levenshtein, Jaro-Winkler) above a threshold. Contrast *exact duplicate detection*. See [../03-engine/03-duplicate-detection.md](../03-engine/03-duplicate-detection.md).

## H

**Health Score**
A single 0–100 measure of dataset quality, computed as a weighted aggregate across the six *dimensions*. Per-rule outcomes are scored Passed = 1 / Warning = 0.5 / Failed = 0, weighted by affected-row ratio and configurable dimension weights. Includes a per-dimension breakdown and drill-down to *issues*. See [../03-engine/05-health-score.md](../03-engine/05-health-score.md).

**Hexagonal architecture (Ports & Adapters)**
The architectural style: a pure *domain* core surrounded by *ports* (interfaces) implemented by *adapters*, with all dependencies pointing inward. Keeps the engine independent of UI, frameworks, and I/O. See [../02-architecture/01-architecture-overview.md](../02-architecture/01-architecture-overview.md) and [../09-adr/ADR-002-hexagonal-architecture.md](../09-adr/ADR-002-hexagonal-architecture.md).

## I

**Import-lint**
A CI test that enforces the *dependency rule* by failing the build if a layer imports something it must not (e.g., `domain/` importing Qt or pandas). See [../07-quality/01-testing-strategy.md](../07-quality/01-testing-strategy.md).

**INFO**
The lowest *Severity* level: an informational observation that is not necessarily a problem. See *Severity*.

**Infrastructure layer**
The `infrastructure/` package: the *adapters* that implement `domain/` *ports* using concrete libraries (parsers, exporters, `QSettings` config, session store, logger, filesystem). Depends inward only. See [../02-architecture/01-architecture-overview.md](../02-architecture/01-architecture-overview.md).

**Issue** (Type)
A detected data-quality problem emitted by a *rule*: `rule_id`, *severity*, `message` (plain language), `location` (where in the dataset), and `suggested_fix`. The atomic unit the UI lists, the *Health Score* aggregates, and *fixers* resolve. See [../02-architecture/02-domain-model.md](../02-architecture/02-domain-model.md).

## J

**Journal (applied-fix journal)**
The ordered record of applied *fix commands* captured in a *session*, used for *undo/redo* reconstruction, *crash recovery*, and the optional change-log export. See [../02-architecture/09-session-management.md](../02-architecture/09-session-management.md).

**JSON Lines**
A format where each line is an independent JSON record; supported by the JSON *parser* (streamed via `ijson`) alongside JSON arrays of records. See [../03-engine/09-parsers.md](../03-engine/09-parsers.md).

## L

**Location**
The component of an *Issue* identifying where the problem is (e.g., row index, column, or a row/column range), used to navigate the grid and to scope a *fixer*. See [../02-architecture/02-domain-model.md](../02-architecture/02-domain-model.md).

**Logger** (Port)
The `domain/` port for logging, implemented by an *adapter* over stdlib `logging` with a rotating file handler under the OS-appropriate user-data/log directory. No telemetry; local only. See [../02-architecture/07-error-handling-and-logging.md](../02-architecture/07-error-handling-and-logging.md).

**License key**
An offline, asymmetrically signed license file/key validated locally with no phone-home. Supports a one-time perpetual license and a time-limited free trial, across documented tiers (Free / Pro / Enterprise). See [../08-delivery/03-licensing.md](../08-delivery/03-licensing.md).

## M

**Manifest (`plugin.toml`)**
A *plugin*'s declaration file: `id`, `name`, `version`, `api_version`, entry points, and permissions (filesystem/network declarations). Validated during the *plugin lifecycle*. See [../04-plugins/02-plugin-sdk.md](../04-plugins/02-plugin-sdk.md).

**Memory-map / spill**
Large-file strategies in which a *Dataset* backs onto a memory-mapped file or spills to disk rather than holding everything in RAM, keeping memory bounded. See [../02-architecture/06-large-file-streaming.md](../02-architecture/06-large-file-streaming.md).

**Model/View**
The Qt pattern (via `QAbstractItemModel`) used to present the *Dataset* in the UI with *row-window virtualization*, separating data from rendering. See [../05-ui-ux/01-ui-architecture.md](../05-ui-ux/01-ui-architecture.md).

## P

**Parser** (Port)
The `domain/` port for reading a source file and *streaming* it into a *Dataset*. Implemented per format by *adapters* in `infrastructure/parsers/` (CSV/TSV via pandas + pyarrow, XLSX via openpyxl streaming, XLS via xlrd, JSON via ijson, XML via lxml `iterparse`). See [../03-engine/09-parsers.md](../03-engine/09-parsers.md) and [../09-adr/ADR-004-parsing-libraries.md](../09-adr/ADR-004-parsing-libraries.md).

**Plugin**
A third-party extension package discovered via *entry points* that contributes *rules*, *fixers*, *parsers*, *exporters*, or *schemas*. It ships a *manifest*, targets a *Plugin SDK* `api_version`, and is loaded through the isolated *plugin lifecycle*. A failing plugin cannot crash the app. See [../04-plugins/01-plugin-architecture.md](../04-plugins/01-plugin-architecture.md).

**Plugin lifecycle**
The managed sequence for a plugin: discover → validate manifest → check `api_version` compatibility → load → init → register → (run) → shutdown, with failure isolation at each step. See [../04-plugins/03-plugin-lifecycle-and-security.md](../04-plugins/03-plugin-lifecycle-and-security.md).

**Plugin SDK**
The versioned package exposing the stable public interfaces, base classes, and *manifest* schema that third-party *plugins* build against. See [../04-plugins/02-plugin-sdk.md](../04-plugins/02-plugin-sdk.md).

**Port**
An interface defined in `domain/ports.py` (e.g., `Parser`, `Rule`, `Fixer`, `Exporter`, `SchemaValidator`, `RuleRegistry`, `ConfigStore`, `SessionStore`, `Logger`) that the core depends on and *adapters* implement. The "ports" half of *Hexagonal* architecture. See [../02-architecture/01-architecture-overview.md](../02-architecture/01-architecture-overview.md).

**Preview**
The mandatory before-commit display for any *fix*/*bulk* operation: a *diff* plus an affected-row count, shown so the user confirms changes before they leave *staging*. See [../03-engine/06-fix-engine.md](../03-engine/06-fix-engine.md).

**Profile**
A saved, reusable set of enabled *rules* and their parameters plus session options, letting a user re-run a standardized validation/fix workflow (e.g., an "HR onboarding" profile) across files. Distinct from an *export profile* and from a *schema*. See [../02-architecture/09-session-management.md](../02-architecture/09-session-management.md).

**Progress signal**
A Qt signal (`progress(int)`) emitted by a *worker* to report task completion percentage to the main thread without blocking the UI. See [../02-architecture/05-concurrency-and-threading.md](../02-architecture/05-concurrency-and-threading.md).

## R

**Registry / RuleRegistry** (Port)
The catalog of available *rules*, *fixers*, *parsers*, *exporters*, and *schemas*. Built-ins self-register via a `@register` decorator at import time; third-party contributions arrive via *entry points*. The *composition root* builds it. See [../03-engine/01-rule-engine.md](../03-engine/01-rule-engine.md).

**Representative row**
The row chosen to stand for a *duplicate group* (the "keeper"), used in grouping output and as the default survivor in a future merge operation. See [../03-engine/03-duplicate-detection.md](../03-engine/03-duplicate-detection.md).

**Row-window virtualization**
A UI technique that renders only the visible window of rows (and a small buffer) from a large *Dataset*, so grids stay responsive on million-row files. See [../05-ui-ux/01-ui-architecture.md](../05-ui-ux/01-ui-architecture.md).

**Rule** (Port)
An independent, declarative detector implementing the `Rule` port. Rules can be cell-, column-, row-, cross-row (e.g., duplicates), or dataset-level; they are configurable via parameters, enable/disable per *session* or *profile*, and emit *issues*. Paired with a *Fixer* by `rule_id`. See [../03-engine/01-rule-engine.md](../03-engine/01-rule-engine.md), [../03-engine/02-validation-rules-catalog.md](../03-engine/02-validation-rules-catalog.md).

**Rule engine**
The subsystem that plans rule execution (which rules run per-*chunk* vs. need a full pass), runs the enabled *rules*, and emits *issues* in batches. See [../03-engine/01-rule-engine.md](../03-engine/01-rule-engine.md).

**`rule_id`**
The stable identifier that pairs a *Rule* with its *Fixer* and tags every *Issue* it produces. The key to traceability across detection, fixing, scoring, and the catalog.

**RuleResult** (Type)
The outcome record of running a *rule*, used by the *Health Score* (Passed/Warning/Failed with affected-row information) and reporting. See [../03-engine/05-health-score.md](../03-engine/05-health-score.md).

## S

**Sandboxing / permissions (plugin)**
The model that constrains what a *plugin* may do, declared in its *manifest* (filesystem/network) and enforced so the offline guarantee is preserved — the core blocks network access by default. See [../04-plugins/03-plugin-lifecycle-and-security.md](../04-plugins/03-plugin-lifecycle-and-security.md).

**Schema** (Type)
A user-defined or imported definition of expected structure: per-column name, type, required flag, and constraints (regex/range/enum/unique/format). Used by the *SchemaValidator* to emit typed *issues*; saveable/loadable as JSON; can be inferred as a draft from a sample. See [../03-engine/04-schema-validation.md](../03-engine/04-schema-validation.md).

**SchemaValidator** (Port)
The `domain/` port that validates a *Dataset* against a *Schema* and emits typed *issues*. See [../03-engine/04-schema-validation.md](../03-engine/04-schema-validation.md).

**Session** (Type)
A serializable capture of a working context: source reference, parse options, applied-fix *journal*, active *schema*, and view/filter state. Powers the recent-sessions list and *crash recovery*. See [../02-architecture/09-session-management.md](../02-architecture/09-session-management.md).

**SessionStore** (Port)
The `domain/` port for persisting and loading *sessions* and the *autosave* journal; implemented by a filesystem *adapter* using atomic writes. See [../02-architecture/09-session-management.md](../02-architecture/09-session-management.md).

**Severity** (Type)
The enum classifying an *Issue* as **ERROR**, **WARNING**, or **INFO**. Drives severity colors (colorblind-safe), sorting, and *Health Score* weighting. See [../02-architecture/02-domain-model.md](../02-architecture/02-domain-model.md).

**Staging**
The in-memory layer where *fix commands* are applied before being committed. The user explicitly **Applies** or **Discards** staged changes; the original source file is never mutated. See [../03-engine/06-fix-engine.md](../03-engine/06-fix-engine.md).

**Streaming**
Processing data in *chunks* rather than loading whole files, applied across parsing, validation, fixing, and export so memory stays bounded and the UI fills incrementally. See [../02-architecture/06-large-file-streaming.md](../02-architecture/06-large-file-streaming.md).

**Suggested fix**
The component of an *Issue* proposing how to resolve it, linking the detected problem to the *fixer* that can repair it. See [../02-architecture/02-domain-model.md](../02-architecture/02-domain-model.md).

## T

**TaskManager** (Service)
The application component that owns background *workers*, starts and tracks tasks, supports cooperative *cancellation*, and serializes results back to the main thread. See [../02-architecture/05-concurrency-and-threading.md](../02-architecture/05-concurrency-and-threading.md).

**Timeliness**
A *Health Score* dimension (parenthetical/optional) measuring whether data is current/within expected time bounds. See [../03-engine/05-health-score.md](../03-engine/05-health-score.md).

**Transaction (grouped command)**
A set of *fix commands* (e.g., from a *bulk-fix* or *Fix All*) treated as a single undoable unit on the *undo/redo* stacks. See [../03-engine/07-undo-redo.md](../03-engine/07-undo-redo.md).

## U

**Undo / Redo**
The reversal and reapplication of *fix commands* via the *command pattern*. *FixService* owns two stacks; history is linear in MVP, with *bulk* operations grouped as single *transactions*; exposed through the *Action History*. See [../03-engine/07-undo-redo.md](../03-engine/07-undo-redo.md).

**Uniqueness**
A *Health Score* dimension measuring absence of unwanted duplication (e.g., unique primary keys), informed by *duplicate detection* and unique-constraint rules. See [../03-engine/05-health-score.md](../03-engine/05-health-score.md).

**User-data directory**
The OS-appropriate per-user location where Import Doctor stores configuration, logs, *autosave*/recovery files, and *sessions*. Used for all persistent local state; no data is stored remotely. See [../02-architecture/10-configuration.md](../02-architecture/10-configuration.md).

## V

**Validity**
A *Health Score* dimension measuring whether values conform to expected formats, types, ranges, and enumerations (emails, dates, allowed codes). See [../03-engine/05-health-score.md](../03-engine/05-health-score.md).

## W

**WARNING**
The middle *Severity* level: a probable problem that may not block import but should be reviewed; scored 0.5 in the *Health Score*. See *Severity*.

**Worker** (`Worker(QObject)`)
A `QObject` moved to a `QThread` that performs parse/validate/fix/export work off the main thread, communicating via signals: `progress(int)`, `issuesBatch(list[Issue])`, `finished(...)`, `failed(error)`. Managed by the *TaskManager*. See [../02-architecture/05-concurrency-and-threading.md](../02-architecture/05-concurrency-and-threading.md) and [../09-adr/ADR-005-threading-model.md](../09-adr/ADR-005-threading-model.md).

**Write-ahead journaling**
The *crash-recovery* technique of flushing the *session* and applied-fix *journal* to an *autosave* file before/at each committed *transaction*, using atomic temp-plus-rename writes, so an abnormal exit loses no committed work. See [../02-architecture/08-crash-recovery.md](../02-architecture/08-crash-recovery.md).

---

## Cross-cutting acronyms

| Acronym | Expansion |
|---|---|
| ADR | Architecture Decision Record (see [../09-adr/](../09-adr/)) |
| ATS | Applicant Tracking System (recruiter target systems) |
| BOM | Byte Order Mark (an *encoding* artifact) |
| CDN | Content Delivery Network (hosts the *auto-update* manifest) |
| DI | *Dependency injection* |
| ERP | Enterprise Resource Planning system (e.g., SAP) |
| HRIS | Human Resources Information System |
| MVP | Minimum Viable Product (the first shipped scope) |
| QSS | Qt Style Sheets (used for *theming*) |
| SKU | Stock Keeping Unit (inventory identifier) |
| WTP | Willingness to Pay |
