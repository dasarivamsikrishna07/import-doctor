# UI Layer Architecture

**Document:** 05-ui-ux/01-ui-architecture.md
**Status:** Draft v1.0
**Last updated:** 2026-06-28
**Related:** [../02-architecture/01-architecture-overview.md](../02-architecture/01-architecture-overview.md), [../02-architecture/03-application-services.md](../02-architecture/03-application-services.md), [../02-architecture/05-concurrency-and-threading.md](../02-architecture/05-concurrency-and-threading.md), [../02-architecture/09-session-management.md](../02-architecture/09-session-management.md), [02-design-system-and-theming.md](02-design-system-and-theming.md), [03-screens-and-layouts.md](03-screens-and-layouts.md), [06-diff-viewer-ui.md](06-diff-viewer-ui.md)

## Purpose

This document specifies the architecture of the Import Doctor user-interface layer (the `ui/` package, built on PySide6 / Qt 6 Widgets). It defines how widgets relate to application services, how the Qt Model/View framework wraps the domain `Dataset` and issue collections, how the UI communicates with background `QThread` workers via signals, and how UI-side state (presenters/view-models, navigation, multi-session shells) is managed. The governing rule: **no business logic lives in widgets** — widgets render state and translate user gestures into service calls. All decisions here are subordinate to the locked decisions in the project decision brief.

## Table of Contents

1. [Architectural position of the UI layer](#1-architectural-position-of-the-ui-layer)
2. [Layering rules and the dependency boundary](#2-layering-rules-and-the-dependency-boundary)
3. [Package structure of `ui/`](#3-package-structure-of-ui)
4. [The main window shell](#4-the-main-window-shell)
5. [Docks, panels, and the workspace](#5-docks-panels-and-the-workspace)
6. [Presenters / view-models](#6-presenters--view-models)
7. [Qt Model/View over the domain](#7-qt-modelview-over-the-domain)
8. [UI ↔ worker communication](#8-ui--worker-communication)
9. [Navigation model and command routing](#9-navigation-model-and-command-routing)
10. [Multi-session / multi-document UI](#10-multi-session--multi-document-ui)
11. [UI-side state management](#11-ui-side-state-management)
12. [Error surfacing in the UI](#12-error-surfacing-in-the-ui)
13. [Threading and lifetime rules](#13-threading-and-lifetime-rules)
14. [Testing the UI layer](#14-testing-the-ui-layer)
15. [Open questions / future](#15-open-questions--future)

---

## 1. Architectural position of the UI layer

Import Doctor is a hexagonal (ports & adapters) application. The UI is the **primary driving adapter**: it sits at the outermost ring and drives the application through service interfaces. Dependencies point inward only.

```
        ┌──────────────────────────────────────────────────────────┐
        │  ui/  (PySide6 — widgets, presenters, Qt models)          │
        │   - knows Qt; knows application service interfaces         │
        │   - knows NOTHING about parsers/pandas/lxml internals      │
        └───────────────┬──────────────────────────────────────────┘
                        │ calls (method calls + receives signals)
                        ▼
        ┌──────────────────────────────────────────────────────────┐
        │  application/  (services: ImportService, ValidationService,│
        │   FixService, ExportService, SessionService, TaskManager)  │
        └───────────────┬──────────────────────────────────────────┘
                        │ depends on
                        ▼
        ┌──────────────────────────────────────────────────────────┐
        │  domain/  (pure: Dataset, Issue, Fix, Severity, ports)     │
        └──────────────────────────────────────────────────────────┘
                        ▲ implemented by
        ┌───────────────┴──────────────────────────────────────────┐
        │  infrastructure/  (parsers, exporters, stores, registry)   │
        └──────────────────────────────────────────────────────────┘
```

The UI imports from `application/` and `domain/` (for value types such as `Issue`, `Severity`, `HealthScore`). It must never import from `infrastructure/`. The composition root (`main.py`) constructs concrete services and injects them into the UI; the UI receives only abstractions (service objects and port-typed dependencies). See [../02-architecture/04-dependency-injection.md](../02-architecture/04-dependency-injection.md).

## 2. Layering rules and the dependency boundary

The UI sub-layering, from outermost to innermost:

| Sub-layer | Responsibility | May depend on |
|-----------|----------------|---------------|
| **Widgets / Views** | Pure rendering + input capture. Stateless beyond view state. | Presenters, Qt models, design-system theming |
| **Qt Models** (`QAbstractItemModel` adapters) | Expose domain collections to Qt views. | Domain value types, presenters |
| **Presenters / View-models** | Orchestrate a screen: hold view state, call services, map results to view-friendly DTOs. | Application services, domain value types |
| **UI services / app shell** | Window management, navigation, theme, shortcuts, dialogs. | Presenters, application services |

**Hard rules (enforced by the import-lint test in CI — see [../07-quality/01-testing-strategy.md](../07-quality/01-testing-strategy.md)):**

1. No widget contains validation/fix/parse/export logic. A widget never decides *what* a fix does; it asks `FixService`.
2. No widget performs blocking I/O or CPU-bound work. Such work is dispatched to the `TaskManager`.
3. No `import infrastructure.*` anywhere under `ui/`.
4. Domain value types (`Issue`, `Severity`, `HealthScore`, `Fix`) may be referenced for typing and display, but the UI never mutates a `Dataset` directly — mutation flows through `FixService` as `FixCommand`s.
5. Widgets do not construct services; services are injected via constructor parameters from presenters or the shell.

## 3. Package structure of `ui/`

```
ui/
├── app/
│   ├── application.py        # QApplication subclass, palette/theme bootstrap
│   ├── main_window.py        # MainWindow shell (menus, docks, status bar)
│   ├── navigation.py         # NavigationController, view stack, deep links
│   ├── command_router.py     # Maps Command objects → handlers/shortcuts
│   └── shortcuts.py          # ShortcutManager (remappable, persisted)
├── presenters/
│   ├── workspace_presenter.py
│   ├── issue_explorer_presenter.py
│   ├── diff_presenter.py
│   ├── health_presenter.py
│   ├── schema_presenter.py
│   ├── duplicate_presenter.py
│   ├── export_presenter.py
│   └── session_presenter.py
├── models/                   # QAbstractItemModel subclasses + proxies
│   ├── dataset_table_model.py
│   ├── issue_list_model.py
│   ├── issue_filter_proxy.py
│   ├── issue_group_model.py
│   ├── history_model.py
│   └── diff_table_model.py
├── views/                    # QWidget subclasses (dumb-ish)
│   ├── welcome_view.py
│   ├── data_grid_view.py
│   ├── issue_explorer_view.py
│   ├── health_panel.py
│   ├── bulk_action_bar.py
│   ├── history_pane.py
│   ├── diff_view.py
│   ├── schema_editor_view.py
│   ├── duplicate_review_view.py
│   └── command_palette.py
├── dialogs/                  # Modal flows
│   ├── import_options_dialog.py
│   ├── export_dialog.py
│   ├── preferences_dialog.py
│   └── plugin_manager_dialog.py
├── theming/                  # See 02-design-system-and-theming.md
│   ├── theme_manager.py
│   ├── tokens.py
│   └── qss/
└── workers/                  # Thin UI-side worker wrappers (QObject)
    ├── task_bridge.py        # Connects TaskManager signals → presenters
    └── signals.py            # WorkerSignals definitions
```

## 4. The main window shell

`MainWindow(QMainWindow)` is the application shell. It owns no domain state; it composes presenters and views and provides the structural chrome.

Responsibilities:

- Menu bar, toolbar, and status bar.
- A central area that hosts the active session workspace (a `QTabWidget` of sessions — see §10).
- Dockable panels (`QDockWidget`) for Issue Explorer, Health Score, Action History, and (optionally) Schema.
- Global progress + cancellation surface in the status bar (bound to `TaskManager`).
- Hosting the command palette overlay and global shortcut targets.
- Persisting/restoring geometry, dock layout, and theme via `ConfigStore` (`saveState()` / `restoreState()`).

```
┌──────────────────────────────────────────────────────────────────────┐
│ Menu: File  Edit  View  Validate  Fix  Schema  Export  Tools  Help     │
├──────────────────────────────────────────────────────────────────────┤
│ Toolbar: [Open] [Save] [Undo][Redo] | [Validate] [Fix All] | [Export]  │
├───────────────┬──────────────────────────────────────┬───────────────┤
│               │  Session tabs: [ sales.csv * ][ + ]   │               │
│  Issue        │ ┌──────────────────────────────────┐  │  Health       │
│  Explorer     │ │  Data Grid (QTableView)          │  │  Score        │
│  (dock)       │ │                                  │  │  (dock)       │
│               │ └──────────────────────────────────┘  │               │
│               │  Bulk-action bar | Diff preview        │  Action       │
│               │                                        │  History(dock)│
├───────────────┴──────────────────────────────────────┴───────────────┤
│ Status bar:  Rows: 1,024,000  | Issues: 3,420 | [▓▓▓░░ 62%] [Cancel]   │
└──────────────────────────────────────────────────────────────────────┘
```

The shell is intentionally thin. It wires together a `WorkspacePresenter` per session and forwards menu/toolbar/shortcut triggers to the `CommandRouter` (§9). All screen layouts are detailed in [03-screens-and-layouts.md](03-screens-and-layouts.md).

## 5. Docks, panels, and the workspace

Panels are `QDockWidget`s so users can detach, resize, hide, and re-arrange them; layout is persisted per [../02-architecture/10-configuration.md](../02-architecture/10-configuration.md). Default docks:

| Panel | Default position | Toggle | Backing presenter |
|-------|------------------|--------|-------------------|
| Issue Explorer | Left | `View ▸ Issues` / `F8` | `IssueExplorerPresenter` |
| Health Score | Right (top) | `View ▸ Health` | `HealthPresenter` |
| Action History | Right (bottom) | `View ▸ History` | `SessionPresenter` |
| Schema | Right (tab) | `View ▸ Schema` | `SchemaPresenter` |
| Diff Preview | Bottom (center) or full view | contextual | `DiffPresenter` |

The **central workspace** for a session is a composite widget combining the data grid, the bulk-action bar, and an inline diff/preview surface. It is owned by `WorkspacePresenter`, which is the coordination hub for one open session.

## 6. Presenters / view-models

Each screen gets a **presenter** (a Supervising-Presenter / MVP variant). The presenter:

- Holds **view state** (current selection, filter set, sort, scroll anchor, busy flags).
- Holds references to injected **application services**.
- Translates user intents (method calls from the view) into service calls and `TaskManager` submissions.
- Maps service results / signals into Qt model updates and view-state changes.
- Emits Qt signals the view binds to (e.g. `busyChanged`, `selectionChanged`, `healthUpdated`).

Presenters are plain `QObject`s (so they can use signals/slots and live on the main thread). They are **unit-testable without a running event loop's widgets** by injecting fake services and asserting on emitted signals and model contents.

Illustrative contract:

```python
class WorkspacePresenter(QObject):
    busyChanged = Signal(bool)
    healthUpdated = Signal(HealthScore)
    issuesAppended = Signal(int)           # count appended this batch
    error = Signal(UserFacingError)

    def __init__(
        self,
        session: Session,
        validation: ValidationService,
        fixes: FixService,
        tasks: TaskManager,
        dataset_model: DatasetTableModel,
        issue_model: IssueListModel,
    ) -> None: ...

    # Intents (called by the view / command router)
    def run_validation(self) -> None: ...
    def apply_fix(self, issue_id: IssueId) -> None: ...
    def apply_bulk_fix(self, rule_id: str) -> None: ...
    def undo(self) -> None: ...
    def redo(self) -> None: ...
    def cancel_running_task(self) -> None: ...
```

The presenter never imports Qt widgets; it imports Qt core (`QObject`, `Signal`) and the Qt models it owns. This keeps presenters headless-testable with `pytest-qt`'s `qtbot` and signal spies.

## 7. Qt Model/View over the domain

The data grid and issue lists use Qt's Model/View with custom `QAbstractItemModel`/`QAbstractTableModel` subclasses that **adapt** domain objects. Models are read-mostly adapters; they never own mutation logic.

### 7.1 `DatasetTableModel`

Wraps a domain `Dataset` (the staging view) for the main grid.

- `rowCount()` returns `dataset.n_rows()`; `columnCount()` returns `len(dataset.columns)`.
- `data(index, role)` pulls cell values lazily via `dataset.get(row, col)`; **no full materialization**. Combined with `QTableView`'s viewport virtualization and chunked fetch, this supports millions of rows. See [../02-architecture/06-large-file-streaming.md](../02-architecture/06-large-file-streaming.md).
- Decoration roles overlay issue badges per cell: a cell with an active issue gets a severity color (`BackgroundRole`) and an `ToolTipRole` with the plain-language message.
- A staging-aware role marks staged-but-uncommitted cells distinctly (see [../03-engine/06-fix-engine.md](../03-engine/06-fix-engine.md)).
- Edits made in-grid are *not* applied directly; `setData()` constructs a `FixCommand` and routes it through `FixService`, then signals `dataChanged` after the command lands. This preserves undo/redo and the "source file never mutated" guarantee.

### 7.2 `IssueListModel`

A flat model over the issue collection for one session.

- Columns: Severity, Rule, Message, Location (row/column), Suggested fix, Status (open/staged/fixed/ignored).
- Supports **incremental population**: `appendIssues(batch)` is called as `issuesBatch` signals arrive from the validation worker, using `beginInsertRows`/`endInsertRows` so the view updates without a full reset.
- Backed by a list of `Issue` value objects; ordering preserved as emitted, with sorting handled by the proxy.

### 7.3 Proxies: filtering, grouping, sorting

`IssueFilterProxy(QSortFilterProxyModel)` provides:

- Filter by severity, rule_id, column, status, and free-text search (with debounce in the presenter).
- Filter chips in the view map 1:1 to predicate flags on the proxy.
- Custom `lessThan()` for severity-aware sorting (ERROR > WARNING > INFO, then by location).

`IssueGroupModel` (a tree model) supports **group-by** (by rule, by column, by severity). Grouping is a separate model rather than a proxy because Qt's standard proxy does not aggregate; the group model builds parent nodes lazily.

```
QAbstractItemModel hierarchy
┌──────────────────────────────────────────────────────────┐
│ DatasetTableModel ──► QTableView (data grid, virtualized)  │
│                                                            │
│ IssueListModel ─► IssueFilterProxy ─► QTreeView/QTableView  │
│                 └► IssueGroupModel (group-by mode)          │
│                                                            │
│ HistoryModel ──► QListView (Action History)                │
│ DiffTableModel × 2 ──► two synced QTableViews (diff)        │
└──────────────────────────────────────────────────────────┘
```

### 7.4 Selection model

A shared `QItemSelectionModel` links the issue list selection to the data-grid highlight and the diff preview. Selecting an issue scrolls the grid to its location and loads the diff for that change. This is coordinated by the presenter, not by direct view-to-view coupling.

## 8. UI ↔ worker communication

All parse / validate / fix / export work runs off the main thread. The UI never blocks the event loop. The mechanism is the `Worker(QObject)`-moved-to-`QThread` pattern owned by `TaskManager` (see [../02-architecture/05-concurrency-and-threading.md](../02-architecture/05-concurrency-and-threading.md)).

### 8.1 Signal contract

Workers expose the locked signal set:

```python
class WorkerSignals(QObject):
    progress = Signal(int)                  # 0..100
    issuesBatch = Signal(list)              # list[Issue], streamed
    healthUpdated = Signal(object)          # HealthScore (partial/final)
    finished = Signal(object)               # result payload
    failed = Signal(object)                 # UserFacingError
```

### 8.2 Flow

```
Presenter                TaskManager            Worker (QThread)         Qt Model/View
   │  run_validation()        │                      │                       │
   ├─────────────────────────►│  submit(task)        │                       │
   │                          ├─────────────────────►│ start()               │
   │  busyChanged(True) ◄─────┤                      │                       │
   │                          │   progress(31) ◄─────┤                       │
   │  (update status bar)     │                      │                       │
   │                          │ issuesBatch([...]) ◄──┤                       │
   │  appendIssues(batch) ────┼──────────────────────┼──────────────────────►│ beginInsertRows
   │                          │ healthUpdated(hs) ◄───┤                       │
   │  healthUpdated(hs) (UI)  │                      │                       │
   │                          │   finished(res) ◄────┤ thread quits          │
   │  busyChanged(False) ◄────┤                      │                       │
```

Key rules:

- **Cross-thread communication is signals only.** Workers never touch widgets or Qt models directly. Qt's queued connections marshal payloads to the main thread.
- **Payloads are immutable/value objects** (`Issue`, `HealthScore`, result DTOs) to avoid shared-mutable-state races.
- **Batched streaming**: validation emits `issuesBatch` so the issue list and grid fill incrementally; the first batch typically arrives < 2 s (NFR target).
- **Cancellation** is cooperative: the presenter calls `TaskManager.cancel(task_id)`, which sets a cancellation token the worker checks between chunks. The UI shows a "Cancelling…" state until `finished`/`failed` confirms.
- **Back-pressure**: if batches arrive faster than the model can ingest, the `TaskBridge` coalesces multiple batches per event-loop tick to keep the UI responsive.

### 8.3 `TaskBridge`

`workers/task_bridge.py` is the single UI-side adapter that subscribes to `TaskManager`/worker signals and fans them out to the correct presenter by `task_id`. It is the only place that knows about live tasks, keeping presenters decoupled from task identity management.

## 9. Navigation model and command routing

### 9.1 Commands

Every user-invokable action is modeled as a **Command** with a stable id, label, optional icon, an `enabled` predicate, and a handler. Commands are the single source of truth shared by:

- Menu items and toolbar buttons,
- Keyboard shortcuts (see [04-keyboard-shortcuts.md](04-keyboard-shortcuts.md)),
- The command palette (see [03-screens-and-layouts.md](03-screens-and-layouts.md)).

```python
@dataclass(frozen=True)
class Command:
    id: str                      # e.g. "fix.applyAll"
    title: str                   # "Fix All Suggested"
    category: str                # "Fix"
    handler: Callable[[], None]
    is_enabled: Callable[[], bool] = lambda: True
    default_shortcut: str | None = None
```

The `CommandRouter` registers commands, resolves enablement (driven by the active presenter's state), and dispatches. The `ShortcutManager` binds `QShortcut`/`QKeySequence` to command ids; the command palette searches command titles/categories. This guarantees the three invocation surfaces stay consistent.

### 9.2 Navigation

`NavigationController` manages which view is active in the central area and supports **deep links / locations** of the form `session://<id>/issue/<issue_id>` and `session://<id>/cell/<row>/<col>`. Selecting an issue, jumping from the health panel drill-down, or restoring a session all resolve to a location and the controller focuses the right view + selection. Navigation keeps a small forward/back history (Alt+Left/Right) for issue triage flow.

## 10. Multi-session / multi-document UI

Import Doctor supports multiple open sessions concurrently (e.g. several files under review). The UI uses a **document-per-tab** model in the central area.

```
┌ Session tabs ───────────────────────────────────────────────┐
│ [ employees.xlsx ] [ q2_sales.csv * ] [ vendors.json ] [ + ] │
└──────────────────────────────────────────────────────────────┘
```

- Each tab owns one `WorkspacePresenter` + its Qt models, bound to one domain `Session` (see [../02-architecture/09-session-management.md](../02-architecture/09-session-management.md)).
- Docks (Issue Explorer, Health, History, Schema) are **shell-level singletons** that re-bind to the *active* tab's presenter on tab change. This avoids N copies of each dock while keeping context coherent.
- A `*` in the tab label indicates unsaved staged changes; closing a dirty tab prompts to apply/discard/cancel.
- Background tasks continue per-session even when their tab is not focused; the status bar shows the active tab's task, and a tray of per-session progress chips shows the rest.
- Crash recovery restores all previously open sessions and their staged-fix journals on next launch (see [../02-architecture/08-crash-recovery.md](../02-architecture/08-crash-recovery.md)).

## 11. UI-side state management

State is partitioned by ownership to avoid a global mutable store:

| State category | Owner | Persisted? | Where |
|----------------|-------|-----------|-------|
| Domain/session data (dataset, issues, fix journal, schema) | Application/domain (`Session`) | Yes (session file + autosave) | `SessionStore` |
| View state (selection, filters, sort, scroll, group-by, dock layout) | Presenters + `MainWindow` | Partially (in session for filters; in config for layout) | presenter fields / `ConfigStore` |
| App preferences (theme, density, shortcuts, recent files) | App shell | Yes | `ConfigStore` (QSettings) |
| Transient UI (busy flags, hover, in-flight task ids) | Presenters / `TaskBridge` | No | in-memory |

Principles:

- **Single direction of truth flow**: services own domain truth; presenters derive view state; views render. Views never hold authoritative state.
- **Filters and view config are part of the `Session`** so reopening a session restores the user's working context.
- **No singletons for domain state.** Only infrastructural concerns (theme manager, config store, command registry) are app-wide singletons injected from the composition root.

## 12. Error surfacing in the UI

Services raise typed domain exceptions; the application boundary converts them into `UserFacingError` value objects (`title`, `plain_message`, `details`, `suggested_action`, `severity`). The UI never shows raw stack traces (full detail goes to the log). Surfacing channels:

- **Blocking/critical** (e.g. cannot open file): modal `QMessageBox` with title, plain message, and an expandable "Details" section.
- **Non-blocking** (e.g. one rule failed during a batch): inline banner in the affected panel + a log entry; the rest of validation continues.
- **Worker `failed` signal**: routed by `TaskBridge` to the originating presenter, which clears busy state and shows the appropriate channel.

See [../02-architecture/07-error-handling-and-logging.md](../02-architecture/07-error-handling-and-logging.md).

## 13. Threading and lifetime rules

- **Main thread only** for any `QWidget`, `QAbstractItemModel`, `QPixmap`, painter, or `QAction`.
- Workers live on their `QThread`; their `QObject`s are created with no parent and `moveToThread()`-ed.
- `QThread` objects are owned by `TaskManager`; threads are `quit()`+`wait()`-ed on shutdown; the main window's `closeEvent` cancels and joins outstanding tasks before exit.
- Qt object parenting is used for deterministic teardown of widgets; presenters are parented to their owning view or the window.
- No Python-level shared mutable state between threads except the cancellation token (atomic flag) and the queued-signal payloads.

## 14. Testing the UI layer

Per [../07-quality/01-testing-strategy.md](../07-quality/01-testing-strategy.md):

- **Presenter tests** (fast, no widgets): inject fake services, drive intents, assert on emitted signals and Qt model contents using `pytest-qt` `qtbot` + `waitSignal`.
- **Model tests**: feed synthetic datasets/issue batches; assert `data()`, roles, incremental insert correctness, filter/sort/group behavior.
- **Worker-bridge tests**: simulate `progress`/`issuesBatch`/`finished`/`failed` and assert presenter reactions and cancellation.
- **Smoke/UI tests**: instantiate `MainWindow` with fakes, open a fixture file end-to-end, assert issues appear and a fix applies. Kept thin (UI coverage is smoke-level by policy).
- **Accessibility checks**: see [05-accessibility.md](05-accessibility.md).

## 15. Open questions / future

- **Split-view / compare two sessions** side by side (beyond tabs) — deferred.
- **Detachable session windows** (multi-monitor) vs tab-only — current decision is tabs; revisit post-MVP.
- **Reactive binding micro-framework** vs hand-wired signals — staying hand-wired for transparency and testability in v1.
- **Plugin-contributed views/panels** docking into the shell — interface sketched in [../04-plugins/01-plugin-architecture.md](../04-plugins/01-plugin-architecture.md); UI contribution points to be specified in a later revision.
