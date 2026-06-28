# Concurrency and Threading

**Document:** 02-architecture/05-concurrency-and-threading.md
**Status:** Draft v1.0
**Last updated:** 2026-06-28
**Related:** [01-architecture-overview.md](01-architecture-overview.md), [03-application-services.md](03-application-services.md), [06-large-file-streaming.md](06-large-file-streaming.md), [07-error-handling-and-logging.md](07-error-handling-and-logging.md), [../03-engine/01-rule-engine.md](../03-engine/01-rule-engine.md), [../09-adr/ADR-005-threading-model.md](../09-adr/ADR-005-threading-model.md)

## Purpose
Import Doctor performs long-running, CPU- and I/O-heavy work (parsing 500 MB files, validating
a million rows, applying bulk fixes, exporting). This document specifies the concurrency model
that keeps the UI responsive while that work runs: a strict main-thread-only Qt rule, `QThread`
workers built on the `Worker(QObject)` pattern, a typed signal contract, a `TaskManager` that
owns worker lifecycles, cooperative cancellation, and backpressure for streamed issue batches.

## Table of Contents
1. [Design goals and non-goals](#1-design-goals-and-non-goals)
2. [Thread topology](#2-thread-topology)
3. [The Worker(QObject) pattern](#3-the-workerqobject-pattern)
4. [Signal contract](#4-signal-contract)
5. [TaskManager](#5-taskmanager)
6. [Cooperative cancellation](#6-cooperative-cancellation)
7. [Backpressure and batched streaming](#7-backpressure-and-batched-streaming)
8. [Thread-safety rules](#8-thread-safety-rules)
9. [Sequence diagrams](#9-sequence-diagrams)
10. [Error propagation across threads](#10-error-propagation-across-threads)
11. [Edge cases and failure modes](#11-edge-cases-and-failure-modes)
12. [Testing](#12-testing)
13. [Open questions / Future](#13-open-questions--future)

---

## 1. Design goals and non-goals

**Goals**
- The Qt event loop (UI) never blocks for more than one frame (~16 ms target) regardless of file size.
- Long operations are interruptible at sub-second granularity (cooperative cancellation).
- Results stream to the UI incrementally so the user sees value within the performance budget
  ("first issues visible < 2 s" — see [../07-quality/02-performance-and-benchmarks.md](../07-quality/02-performance-and-benchmarks.md)).
- The threading mechanism is invisible to `domain/` and `application/`: those layers know nothing
  about Qt. Threading lives entirely in `ui/` plumbing plus an `infrastructure/` task adapter.

**Non-goals**
- No `multiprocessing` / process pool in MVP. The GIL is acceptable because the heavy primitives
  (pyarrow, pandas, openpyxl, lxml) release it during I/O and C-level compute. Process isolation
  is a documented Future option for CPU-bound fuzzy duplicate detection.
- No `asyncio`. The app is event-driven through Qt's loop, not an asyncio loop.
- No shared mutable domain state across threads. Workers own their data; results cross threads
  as immutable messages.

---

## 2. Thread topology

```
+-----------------------------------------------------------+
|  Main (GUI) thread                                        |
|  - QApplication event loop                                |
|  - ALL QWidget / QAbstractItemModel access                |
|  - Services invoked for *short* synchronous ops only      |
|  - TaskManager (lives on main thread; owns workers)       |
|                                                           |
|   submit(task)            signals (queued connections)    |
|        |                          ^                        |
|        v                          |                        |
+--------|--------------------------|------------------------+
         |                          |
   +-----v-----+   +-----------+   +-----------+
   | QThread 1 |   | QThread 2 |   | QThread N |   (worker threads)
   | Worker A  |   | Worker B  |   | Worker C  |
   | parse     |   | validate  |   | export    |
   +-----------+   +-----------+   +-----------+
```

- **Exactly one** GUI thread. Created implicitly by `QApplication` in `main.py`.
- **Zero-to-N** worker threads, created on demand by the `TaskManager`. A small bounded pool
  (default size = `min(4, os.cpu_count())`, configurable — see
  [10-configuration.md](10-configuration.md)) caps concurrent heavy tasks; excess submissions queue.
- Worker threads NEVER import `ui/` and NEVER touch a `QWidget`. They operate on `domain/` and
  `application/` objects only.

Cross-thread communication is **exclusively** via Qt signals/slots using
`Qt.ConnectionType.QueuedConnection` (Qt selects this automatically when sender and receiver live
in different threads). Queued connections marshal arguments through the receiver thread's event
loop, which is what makes them safe.

---

## 3. The Worker(QObject) pattern

Import Doctor uses the **moveToThread** idiom, not `QThread` subclassing. Subclassing `QThread`
and overriding `run()` is rejected because only `run()` then executes in the new thread while the
`QThread` object itself lives in the creating thread — a common source of accidental cross-thread
access. Instead:

1. Create a plain `QThread` (no subclass).
2. Create a `Worker(QObject)` whose slots contain the work.
3. `worker.moveToThread(thread)`.
4. Connect `thread.started` → `worker.run`; connect `worker.finished`/`worker.failed` → cleanup.
5. `thread.start()`.

```python
# ui/threading/worker.py  (illustrative — not full implementation)
from PySide6.QtCore import QObject, Signal, Slot

class Worker(QObject):
    """Base for all background work. Subclasses implement `execute()`.

    Lives on a worker QThread after moveToThread(). MUST NOT touch any QWidget.
    """
    progress     = Signal(int)              # 0..100 percent (monotonic, coalesced)
    issuesBatch  = Signal(list)             # list[Issue], emitted incrementally
    message      = Signal(str)              # optional human-readable status line
    finished     = Signal(object)           # terminal success; payload is the result
    failed       = Signal(object)           # terminal error; payload is an AppError

    def __init__(self, token: "CancellationToken") -> None: ...

    @Slot()
    def run(self) -> None:
        try:
            result = self.execute()                 # heavy work happens here
        except OperationCancelled:
            self.failed.emit(CancelledError())      # treated as a clean terminal state
        except AppError as err:
            self.failed.emit(err)                   # typed domain error -> UI dialog
        except Exception as exc:                    # unexpected -> wrap, log, surface
            self.failed.emit(UnexpectedError.wrap(exc))
        else:
            self.finished.emit(result)

    def execute(self) -> object:                    # implemented by subclasses
        raise NotImplementedError
```

Concrete workers wrap an application service call:

```python
class ParseWorker(Worker):
    def __init__(self, source, options, parser, token): ...
    def execute(self):
        return self._parse_service.parse(
            self._source, self._options,
            on_progress=self.progress.emit,        # service pushes progress out
            token=self._token,
        )

class ValidateWorker(Worker):
    def execute(self):
        return self._validation_service.validate(
            self._dataset, self._profile,
            on_batch=self.issuesBatch.emit,        # streamed issue batches
            on_progress=self.progress.emit,
            token=self._token,
        )
```

Note the application services accept plain callables (`on_progress`, `on_batch`) and a
`CancellationToken` — they have **no Qt dependency**. The worker adapts service callbacks to Qt
signals. This preserves the hexagonal dependency rule.

---

## 4. Signal contract

Every worker exposes the same terminal-state machine. Exactly one of `finished` / `failed` fires,
once, and is always the last signal for that task.

| Signal | Payload | Thread emitted | When | Cardinality |
|---|---|---|---|---|
| `progress(int)` | percent `0..100` | worker | periodically between chunks | 0..N, monotonic non-decreasing |
| `issuesBatch(list[Issue])` | batch of issues | worker | as validation produces issues | 0..N |
| `message(str)` | status text | worker | phase changes ("Sniffing dialect…") | 0..N |
| `finished(object)` | result payload | worker | success | 0 or 1 (terminal) |
| `failed(AppError)` | typed error | worker | error or cancellation | 0 or 1 (terminal) |

**Invariants**
- `finished` XOR `failed` — never both, never neither (a worker that returns without emitting a
  terminal signal is a bug caught in tests).
- No signal fires after the terminal signal.
- `progress` is **monotonic**; the receiver may coalesce. The worker should not emit more than
  ~20 progress updates/second (see backpressure, §7).
- Payloads crossing the thread boundary must be **picklable-grade plain data** conceptually:
  `Issue` is a frozen dataclass; result payloads are domain objects with no Qt references and no
  thread-affine handles. (Qt copies signal arguments for queued connections; we keep them simple
  and immutable to avoid sharing mutable state.)

Receivers (in `ui/`) connect on the main thread:

```python
worker.progress.connect(self._on_progress)         # QueuedConnection (auto)
worker.issuesBatch.connect(self.issue_model.append_batch)
worker.finished.connect(self._on_finished)
worker.failed.connect(self._on_failed)
```

---

## 5. TaskManager

`TaskManager` is a main-thread `QObject` that owns the lifecycle of every background task. It is
the single chokepoint through which the UI starts work. UI controllers do **not** create `QThread`s
directly.

```python
# ui/threading/task_manager.py (illustrative)
class TaskHandle:
    id: str
    kind: str                       # "parse" | "validate" | "fix" | "export" | "dedup"
    token: CancellationToken
    def cancel(self) -> None: ...

class TaskManager(QObject):
    taskStarted  = Signal(str)      # task id
    taskFinished = Signal(str)
    taskFailed   = Signal(str, object)

    def submit(self, worker: Worker, *, kind: str,
               on_finished, on_failed,
               on_progress=None, on_batch=None) -> TaskHandle: ...
    def cancel(self, task_id: str) -> None: ...
    def cancel_all(self) -> None: ...
    def active(self) -> list[TaskHandle]: ...
    def shutdown(self, timeout_ms: int = 5000) -> None: ...   # called on app quit
```

Responsibilities:
1. **Thread lifecycle.** Creates a `QThread`, moves the worker onto it, wires
   `thread.started → worker.run`, starts the thread. On terminal signal it calls
   `thread.quit()`, `thread.wait()`, then schedules `worker.deleteLater()` and
   `thread.deleteLater()`. This avoids the classic "QThread destroyed while still running"
   warning and use-after-free.
2. **Ownership.** Keeps a registry `{task_id: (thread, worker, handle)}` so nothing is garbage
   collected mid-flight (a dropped Python reference to a live `QThread`/`Worker` is a crash).
3. **Pooling / queueing.** Enforces the max-concurrent limit; queues overflow submissions and
   drains the queue as tasks complete.
4. **Cancellation routing.** `cancel(id)` flips the task's `CancellationToken`.
5. **Result marshaling.** Because signals are queued, callbacks always run on the main thread —
   the UI can safely update widgets and models from them.
6. **Graceful shutdown.** On `aboutToQuit`, `shutdown()` cancels all tasks, waits up to a timeout,
   and forces termination only as a last resort (logged as abnormal — see
   [08-crash-recovery.md](08-crash-recovery.md)).

**Concurrency policy between task kinds**
- Parsing a document and validating it are sequential (validate needs a `Dataset`).
- Export and validation of *different* documents may run concurrently (multi-document, see
  [09-session-management.md](09-session-management.md)).
- Only one mutating task (fix apply / export commit) per document at a time; the `TaskManager`
  refuses a second mutating submission for the same document id and the UI disables the action.

---

## 6. Cooperative cancellation

There is no safe forced thread kill in Qt/Python. Cancellation is **cooperative**: a shared
`CancellationToken` is checked at chunk boundaries.

```python
# domain/cancellation.py  (pure Python; no Qt)
class CancellationToken:
    """Thread-safe one-way flag. Set from any thread; read in the worker loop."""
    def cancel(self) -> None: ...           # idempotent
    @property
    def cancelled(self) -> bool: ...        # atomic read
    def raise_if_cancelled(self) -> None:   # raises OperationCancelled
        if self.cancelled:
            raise OperationCancelled()
```

Internally backed by `threading.Event` (atomic, no lock needed for the boolean). It lives in
`domain/` precisely because services must check it without importing Qt.

**Check points** (services check between units of work, never inside a tight inner loop):
- After each parsed chunk.
- After each rule batch / chunk during validation.
- After each N rows during a fix apply (N default 10 000).
- After each written block during export.

```python
def validate(self, dataset, profile, *, on_batch, on_progress, token):
    for i, chunk in enumerate(dataset.chunks(self._chunk_size)):
        token.raise_if_cancelled()                 # cooperative check
        issues = self._run_rules(chunk, profile)
        if issues:
            on_batch(issues)                       # -> issuesBatch signal
        on_progress(percent(i, total))
```

On cancellation the service raises `OperationCancelled`, the worker catches it and emits `failed`
with a `CancelledError`, the UI treats it as a clean stop (no error dialog; a "Cancelled" toast),
and any partial in-memory results are discarded or kept per task kind (validation keeps issues
found so far and marks the run "partial"; export deletes its temp file — see §11).

---

## 7. Backpressure and batched streaming

Validation can produce issues far faster than the UI model can absorb them. Emitting one signal
per issue would flood the main thread's event queue and freeze it (the opposite of the goal).
Two mechanisms prevent this:

**1. Batching (worker side).** The validation service buffers issues and flushes via `on_batch`
when either threshold trips:
- batch size ≥ `ISSUE_BATCH_SIZE` (default 500), or
- time since last flush ≥ `ISSUE_BATCH_INTERVAL_MS` (default 100 ms).

This bounds signal frequency to ~10/s under load while keeping latency low when issues are sparse.

**2. Bounded queue / drain-aware throttle (manager side).** The `TaskManager` tracks the depth of
the main thread's pending issue-append work. The `IssueTableModel.append_batch` is O(batch) and
emits minimal `rowsInserted` ranges. If the model signals it is behind (its internal pending
buffer exceeds `ISSUE_UI_HIGHWATER`, default 50 000 staged rows), the manager sets a soft
backpressure flag the service polls via the same callback channel; the service then increases its
batch size and decreases progress-emit frequency. Issues are never dropped — they are coalesced
into larger, less frequent batches.

```
worker (producer)                       main thread (consumer)
  buffer issues ──flush 500/100ms──▶  issue_model.append_batch
       ▲                                     │
       └──── backpressure(highwater?) ◀──────┘  (raise batch size, lower cadence)
```

Progress signals are also coalesced: the UI updates a `QProgressBar` at most every 50 ms via a
single-shot repaint, independent of how often `progress` fires.

---

## 8. Thread-safety rules

These rules are normative. Violations are caught in code review and by the runtime checks below.

1. **Widgets and item models are main-thread only.** Never call any `QWidget` or
   `QAbstractItemModel` method from a worker. Updates happen only inside slots connected to worker
   signals (which run on the main thread via queued connections).
2. **No domain object is mutated by two threads.** A worker owns its working `Dataset`/staging
   exclusively for the duration of the task. Results are handed off (ownership transfer) via the
   `finished` payload; the producer drops its reference.
3. **`Issue` and result payloads are immutable** (frozen dataclasses). Safe to read on the main
   thread after emission.
4. **`CancellationToken` is the only intentionally-shared mutable object** and is internally
   synchronized.
5. **`QObject` thread affinity:** a `Worker` belongs to its `QThread` after `moveToThread`. Do not
   call its methods directly from the main thread — interact only through signals/slots and the
   `TaskManager`.
6. **Logging is thread-safe** (stdlib `logging` handlers are). Workers log freely; see
   [07-error-handling-and-logging.md](07-error-handling-and-logging.md).
7. **No `QTimer` in workers** unless the worker runs its own event loop (it does not, by default —
   `run()` is a straight-line slot). Use time checks against `time.monotonic()` for cadence.
8. **Singletons** (registry, config) are read-only or internally synchronized; the `RuleRegistry`
   is fully populated at startup (import time) and treated as immutable thereafter.

**Debug-build guard.** In debug builds a `assert QThread.currentThread() is qApp.thread()`
decorator (`@main_thread_only`) wraps model/widget mutators to catch violations early.

---

## 9. Sequence diagrams

### 9.1 Parse flow (open a file)

```
User      MainWindow      TaskManager     QThread/ParseWorker   ParseService(infra parser)
 |  Ctrl+O    |                |                    |                      |
 |----------->|                |                    |                      |
 |        choose file          |                    |                      |
 |            |  submit(ParseWorker, kind=parse)    |                      |
 |            |--------------->| create QThread     |                      |
 |            |                | moveToThread       |                      |
 |            |                | start() ---------> | run()                |
 |            |                |                    | execute()----------> | sniff dialect / charset
 |            |                |                    |   progress(5) <------ |
 |            |<--- progress(5)(queued) ----------- |                      |
 |  progress bar updates       |                    | stream chunks -----> | build Arrow Dataset
 |            |<--- progress(40,70,...) ----------- |                      |
 |            |                |                    | <----- Dataset ----- | finished
 |            |<--- finished(Dataset)(queued) ----- | finished.emit       |
 |   show grid (virtualized)   | quit()+wait()+deleteLater()              |
 |<-----------|                |                    |                      |
```

After `finished`, the UI typically auto-chains a validate task (§9.2) if the active profile is set
to validate-on-open.

### 9.2 Validate flow (streamed issues)

```
MainWindow   TaskManager   ValidateWorker      ValidationService        IssueTableModel
   | submit(validate)           |                     |                       |
   |------------>| start ------> run() -------------> validate(...)            |
   |             |               |              for chunk in dataset.chunks(): |
   |             |               |                 token.raise_if_cancelled()  |
   |             |               |                 run rules -> issues         |
   |             |               | <-- on_batch ----  flush(500 or 100ms)      |
   |  issuesBatch(list) (queued) |                     |                       |
   |--------------------------------------------------------------------------> append_batch()
   |             |               | <-- on_progress --- percent                 |  rowsInserted
   |  progress (coalesced)       |                     |                       |
   |             |   ... repeats until last chunk ...                          |
   |             |               | <-- return RuleResult/HealthScore --------- |
   |  finished(summary) (queued) | finished.emit                              |
   | update health badge, enable Fix actions          |                       |
```

### 9.3 Cancellation mid-validate

```
User clicks Cancel
   MainWindow -> TaskManager.cancel(task_id) -> token.cancel()   (main thread)
   ValidateWorker (worker thread): next token.raise_if_cancelled() -> OperationCancelled
      -> Worker.run catch -> failed.emit(CancelledError)
   MainWindow slot _on_failed: isinstance CancelledError -> show "Cancelled", keep partial issues,
      mark run as PARTIAL, re-enable Validate.
   TaskManager: quit()+wait()+deleteLater() the thread/worker.
```

---

## 10. Error propagation across threads

Errors raised inside `execute()` never cross the thread boundary as exceptions (they cannot —
exceptions don't propagate across threads). They are caught in `Worker.run`, normalized to a typed
`AppError`, and re-emitted as `failed(error)`. The main-thread slot maps the error to a
plain-language dialog. Full detail (including the original traceback captured at catch time) goes
to the log. See [07-error-handling-and-logging.md](07-error-handling-and-logging.md) for the typed
exception hierarchy and dialog mapping.

Key points:
- The traceback is captured in the worker thread (`traceback.format_exc()`) and attached to the
  `AppError` so the main thread can log it even though it never saw the raise.
- `OperationCancelled` is a special case — surfaced as a non-error terminal state.
- Unexpected exceptions (not subclasses of `AppError`) are wrapped in `UnexpectedError`, logged at
  ERROR, and trigger a generic "Something went wrong" dialog plus an offer to view/save the local
  crash report. They do not crash the process.

---

## 11. Edge cases and failure modes

| Scenario | Handling |
|---|---|
| User closes window while a task runs | `shutdown()` cancels all, waits `timeout`; if a worker ignores the token (bug), forced thread terminate is last resort and logged as abnormal exit; crash recovery autosave already flushed (see [08-crash-recovery.md](08-crash-recovery.md)). |
| Worker raises before any progress | `failed` still fires; UI shows error; no partial state retained. |
| Same task double-submitted (double click) | UI disables the action on submit; `TaskManager` also dedups by `(kind, document_id)` for mutating kinds. |
| Cancel arrives after `finished` already queued | Token set is a no-op; the already-queued `finished` is delivered; UI ignores cancel for a completed task. |
| Validation cancelled | Partial issues kept, run flagged PARTIAL, health score not finalized. |
| Export cancelled / failed | Temp output file deleted (atomic write never renamed into place); source untouched. |
| Fix apply cancelled | Staging layer rolled back to pre-task snapshot; undo stack unchanged. |
| Signal payload too large (huge result) | Result is a handle to an Arrow-backed `Dataset`, not a copy; only metadata/summary crosses as plain data. |
| Worker thread leaks (missing deleteLater) | Caught by `TaskManager` registry teardown and by tests asserting `QThread` count returns to baseline. |

---

## 12. Testing

- **pytest-qt** with `qtbot.waitSignal(worker.finished, timeout=...)` to assert terminal signals.
- Fake services (in-memory `Dataset`) drive workers without real files.
- Cancellation tests: start a long fake task, call `cancel`, assert `failed(CancelledError)` and
  that no `finished` follows.
- Signal-contract tests: assert exactly one terminal signal; assert no signal after terminal.
- Backpressure tests: feed 1M synthetic issues, assert batch count is bounded and the model
  receives all issues without loss.
- Thread-affinity tests: assert workers never touch the model; the `@main_thread_only` guard
  raises in tests if violated.
- Leak tests: assert active `QThread` count returns to baseline after each task.

See [../07-quality/01-testing-strategy.md](../07-quality/01-testing-strategy.md).

---

## 13. Open questions / Future

- **Process pool for fuzzy dedup.** Token/Levenshtein over millions of rows is CPU-bound and
  GIL-limited; a `concurrent.futures.ProcessPoolExecutor` adapter behind the same `TaskManager`
  API is a candidate. Requires picklable chunked inputs and an Arrow IPC handoff.
- **Priority lanes.** Interactive ops (cell edit revalidation) preempting bulk validation.
- **Per-task memory budgets** enforced by the manager (coordinated with
  [06-large-file-streaming.md](06-large-file-streaming.md) spill thresholds).
- **Progress ETA** estimation from chunk throughput.
