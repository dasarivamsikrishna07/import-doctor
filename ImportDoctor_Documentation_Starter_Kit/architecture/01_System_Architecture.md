# Import Doctor — System Architecture

**Version:** 1.0 (MVP)
**Last updated:** 2026-06-28
**Stack:** Python 3.12+, PySide6 (Qt6), pandas, openpyxl
**Principles:** Offline, deterministic core (ADR-001), plugin-ready, large-file safe.

> This is the "how to build it" spec. The PRD says *what*; this says *how*.
> Scope is MVP (import → validate → fix → export) but the structure is built so
> v1.1+ features (health score, dedup merge, plugins) drop in without rework.

---

## 1. Architectural Style: Hexagonal (Ports & Adapters)

The **domain core knows nothing about Qt, files, or pandas.** It speaks in plain
Python objects and interfaces (ports). The UI and infrastructure are adapters that
plug into those ports. This is what makes the engine testable headless and the
rules reusable.

```
┌──────────────────────────────────────────────────────────┐
│                     UI Layer (PySide6)                     │
│  MainWindow · IssueTable · DiffView · BulkBar · Export    │
│  (Qt widgets + QAbstractItemModel views; NO business logic)│
└───────────────▲───────────────────────────┬──────────────┘
                │ signals/slots              │ calls
┌───────────────┴───────────────────────────▼──────────────┐
│                  Application Layer (Services)              │
│  SessionService · ImportService · ValidationService       │
│  FixService (undo/redo) · ExportService                   │
│  Orchestrates use-cases; runs work on QThread workers     │
└───────────────▲───────────────────────────┬──────────────┘
                │ uses ports (interfaces)    │
┌───────────────┴───────────────────────────▼──────────────┐
│                      Domain Core (pure)                    │
│  Dataset · Issue · Fix · Severity · RuleResult            │
│  Ports: Parser, Rule, Fixer, Exporter, RuleRegistry       │
│  NO Qt / NO pandas imports here                            │
└───────────────▲───────────────────────────┬──────────────┘
                │ implemented by             │
┌───────────────┴───────────────────────────▼──────────────┐
│                  Infrastructure (Adapters)                 │
│  CsvParser · XlsxParser (pandas/openpyxl)                 │
│  Built-in rule plugins · Fixer impls · File exporters     │
│  ConfigStore (QSettings) · Logger                         │
└──────────────────────────────────────────────────────────┘
```

**Dependency rule:** arrows point inward. UI → App → Domain. Infrastructure
implements Domain ports. Domain depends on nothing.

## 2. Core Domain Model

```python
# domain/models.py  (pure dataclasses, no Qt/pandas)

@dataclass(frozen=True)
class CellRef:
    row: int            # 0-based row index into the dataset
    column: str         # column name

class Severity(enum.Enum):
    ERROR = "error"
    WARNING = "warning"
    INFO = "info"

@dataclass
class Issue:
    rule_id: str
    severity: Severity
    message: str            # plain-language, e.g. "Date '13/30/2026' is not valid"
    cell: CellRef | None    # None for row-level/file-level issues
    suggested_fix: "Fix | None" = None

@dataclass
class Fix:
    rule_id: str
    cell: CellRef
    old_value: object
    new_value: object
    label: str              # for history pane, e.g. "Trim whitespace"
```

`Dataset` wraps the tabular data. In MVP it holds a pandas `DataFrame` internally
but exposes a narrow domain interface so the rest of the core never touches pandas
directly:

```python
class Dataset(Protocol):
    @property
    def columns(self) -> list[str]: ...
    def n_rows(self) -> int: ...
    def get(self, row: int, column: str) -> object: ...
    def set(self, row: int, column: str, value: object) -> None: ...
    def iter_column(self, column: str) -> Iterator[tuple[int, object]]: ...
    def chunks(self, size: int = 50_000) -> Iterator["Dataset"]: ...
```

## 3. Ports (the key interfaces)

```python
# domain/ports.py

class Parser(Protocol):
    def can_parse(self, path: str) -> bool: ...
    def sniff(self, path: str) -> ParseOptions: ...      # delimiter/encoding/header
    def parse(self, path: str, opts: ParseOptions,
              progress: ProgressCb) -> Dataset: ...

class Rule(Protocol):
    id: str
    severity: Severity
    description: str
    def check(self, ds: Dataset) -> Iterator[Issue]: ...   # streaming, yields lazily

class Fixer(Protocol):
    rule_id: str
    def fix(self, ds: Dataset, issue: Issue) -> Fix: ...    # returns a reversible Fix

class Exporter(Protocol):
    def export(self, ds: Dataset, path: str,
               opts: ExportOptions, progress: ProgressCb) -> None: ...
```

A **rule and its fixer are paired by `rule_id`.** A rule may have no fixer
(detection-only, e.g. duplicate detection in MVP).

## 4. Plugin System (MVP: internal; later: external)

Rules and fixers are discovered through a **registry** populated at startup. In MVP,
built-in rules self-register via a decorator; the same registry will later load
external plugins from an entry-point group without touching call sites.

```python
# domain/registry.py
class RuleRegistry:
    def register_rule(self, rule: Rule) -> None: ...
    def register_fixer(self, fixer: Fixer) -> None: ...
    def rules(self) -> list[Rule]: ...
    def fixer_for(self, rule_id: str) -> Fixer | None: ...

# infrastructure/rules/whitespace.py
@register   # appends to the global registry at import time
class TrimWhitespaceRule:
    id = "trim_whitespace"
    severity = Severity.WARNING
    description = "Leading/trailing spaces in text cells"
    def check(self, ds): ...
```

Future external plugins: `importlib.metadata.entry_points(group="importdoctor.rules")`.
This is the only line that changes to go from built-in to third-party. (See `plugins/SDK.md`.)

## 5. Application Services (use-cases)

Each service is plain Python; it receives ports via constructor injection (simple DI,
no framework). Services are driven by the UI but contain **no Qt code** themselves —
they accept callbacks/return values and the UI adapts them onto signals.

| Service | Responsibility |
|---------|---------------|
| `ImportService` | sniff + parse a file into a `Dataset` |
| `ValidationService` | run all registry rules over the dataset, stream `Issue`s |
| `FixService` | apply/undo/redo fixes; owns the **command stack** |
| `ExportService` | write `Dataset` out via an `Exporter` |
| `SessionService` | holds current `Dataset`, issues, and wires the above |

### Undo/Redo = Command pattern
`FixService` keeps two stacks of `Fix` objects. Apply pushes onto undo; undo pops,
inverts (`set(old_value)`), pushes onto redo. The history pane renders the undo stack.

## 6. Threading & Large-File Strategy (critical)

Qt UI runs on the main thread; **all parsing/validation runs on `QThread` workers**
(NFR-2). Pattern:

- `Worker(QObject)` moved to a `QThread`; emits `progress(int)`,
  `issuesBatch(list[Issue])`, `finished(Dataset)`.
- Validation **yields issues in batches** (e.g. every 1–2k) so the table fills
  incrementally — user can start triaging before the full scan completes (FR-9).
- Dataset is read in **chunks** (`Dataset.chunks()`); rules that can run per-chunk do;
  cross-row rules (duplicates) accumulate a hash index.
- The issues table uses `QAbstractTableModel` (virtualized) — only visible rows are
  rendered, so thousands of issues stay smooth (FR-10).
- A **Cancel** button sets a flag the worker checks between chunks.

## 7. Configuration, Logging, Errors

- **Config:** `QSettings` (native registry/plist) via a `ConfigStore` port — last
  export settings, window geometry, recent files (FR-20).
- **Logging:** stdlib `logging`, rotating file handler under the user data dir.
  No telemetry in MVP (offline, privacy).
- **Errors:** parse/validation errors surface as user-facing dialogs in plain
  language (no stack traces); full detail goes to the log file. Domain raises typed
  exceptions (`ParseError`, `UnsupportedFormatError`) caught at the service boundary.

## 8. Testing Strategy

- **Domain/core:** pure unit tests, no Qt, fast. Each rule has a tiny fixture
  DataFrame + asserted issues. This is the bulk of the suite.
- **Services:** test with in-memory fake ports (FakeParser, FakeExporter).
- **UI:** `pytest-qt` for a few smoke/interaction tests (open file → issues appear).
- **Golden files:** dirty-input CSV/XLSX → expected clean output (regression).
- Target: high coverage on domain + services; light on UI.

## 9. Packaging & Distribution

- **Build:** PyInstaller (one-folder for size, one-file for convenience) → Windows
  `.exe` first; Inno Setup or NSIS installer.
- **Auto-update (v1.1+):** simple "check for update" against a static JSON manifest
  on a CDN (still no data leaves the machine; only a version check). Not in MVP.
- **macOS later:** PyInstaller `.app` + notarization.

## 10. Proposed Folder Structure

See `development/Folder_Structure.md` for the full tree. Summary:

```
importdoctor/
  domain/          # pure core: models, ports, registry, command stack
  application/     # services (import, validation, fix, export, session)
  infrastructure/  # parsers, built-in rules+fixers, exporters, config, logging
  ui/              # PySide6 widgets, models, workers
  resources/       # icons, qss styles
  main.py          # composition root: builds registry, wires DI, launches window
tests/
```

## 11. Composition Root

`main.py` is the **only** place that knows every concrete type. It builds the
`RuleRegistry`, instantiates parsers/exporters, constructs services with those
dependencies, creates the `MainWindow`, and runs the Qt event loop. Everything
else receives its dependencies — no global singletons reaching across layers.

## 12. Key Decisions Log (pointers to ADRs)

- **ADR-001:** Core engine has no AI dependency (deterministic, offline).
- Future ADRs: pandas vs. polars for large files; PyInstaller vs. Briefcase;
  plugin entry-point format.
