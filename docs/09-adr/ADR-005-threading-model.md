# ADR-005: Concurrency & Threading Model (Qt Main Thread + QThread Workers)

**Status:** Accepted
**Date:** 2026-06-28
**Related:** [ADR-002-hexagonal-architecture.md](ADR-002-hexagonal-architecture.md), [ADR-004-parsing-libraries.md](ADR-004-parsing-libraries.md), [../02-architecture/05-concurrency-and-threading.md](../02-architecture/05-concurrency-and-threading.md), [../02-architecture/06-large-file-streaming.md](../02-architecture/06-large-file-streaming.md), [../03-engine/01-rule-engine.md](../03-engine/01-rule-engine.md), [../05-ui-ux/01-ui-architecture.md](../05-ui-ux/01-ui-architecture.md), [../07-quality/02-performance-and-benchmarks.md](../07-quality/02-performance-and-benchmarks.md)

## Context

Import Doctor performs long-running, CPU- and I/O-heavy work — parsing, validating, fixing, and
exporting files up to ~1M rows / ~500MB — while remaining a **responsive PySide6 (Qt Widgets)
desktop GUI**. Requirements that shape the concurrency model:

- The UI must **never freeze**; first issues should appear **< 2s**; validation should **stream
  issues incrementally** ([../07-quality/02-performance-and-benchmarks.md](../07-quality/02-performance-and-benchmarks.md)).
- Long operations must be **cancellable**.
- Qt has a **hard rule**: GUI objects (widgets, models) may be touched **only on the main thread**;
  cross-thread communication must go through Qt's signal/slot mechanism (queued connections).
- The work is largely **streaming** over chunks ([ADR-004](ADR-004-parsing-libraries.md)) and the
  data lives in one in-process `Dataset` (Arrow-backed), so moving it across process boundaries
  would be expensive.

We need a model that keeps the UI fluid, integrates with Qt's event loop, supports cancellation
and incremental results, and fits the hexagonal architecture
([ADR-002](ADR-002-hexagonal-architecture.md)).

## Decision

**Run all Qt UI on the main thread only; run all parse/validate/fix/export work on `QThread`
workers, communicating exclusively via Qt signals, coordinated by a `TaskManager`, with
cooperative cancellation.**

### Model

```
   Main thread (Qt event loop)                Worker thread (QThread)
   ┌───────────────────────────┐             ┌───────────────────────────┐
   │ Widgets, QAbstractItem-    │   start →   │ Worker(QObject) moved to   │
   │ Models, dialogs, painting  │ ──────────► │ a QThread                  │
   │                            │             │  runs a long task over     │
   │ TaskManager (owns workers) │ ◄── signals │  Dataset.chunks(size):     │
   │  - start/track/cancel      │  (queued)   │   progress(int)            │
   │  - serialize results back  │             │   issuesBatch(list[Issue]) │
   │                            │             │   finished(result)         │
   │ slots update models/UI     │             │   failed(error)            │
   └───────────────────────────┘             │  checks CancelToken        │
                                              │  between chunks            │
                                              └───────────────────────────┘
```

1. **Pattern:** a `Worker(QObject)` is **moved to** a `QThread` (`moveToThread`) — preferred over
   subclassing `QThread.run` — so the worker's slots execute in the worker thread and signals
   marshal results back to the main thread via **queued connections**.
2. **Signals (canonical):**
   - `progress(int)` — 0–100 or item counts for progress UI;
   - `issuesBatch(list[Issue])` — validation **streams issues in batches** so the UI fills
     incrementally;
   - `finished(...)` — success with a result payload;
   - `failed(error)` — typed error surfaced as a plain-language dialog
     ([../02-architecture/07-error-handling-and-logging.md](../02-architecture/07-error-handling-and-logging.md)).
3. **`TaskManager`** (application layer) **owns** workers/threads, tracks their lifecycle, **
   serializes results back to the main thread**, and exposes start/cancel. It guarantees clean
   thread teardown (quit + wait) and prevents leaks.
4. **Cancellation** is **cooperative**: a `CancelToken` is checked **between chunks** (the natural
   streaming boundary from [ADR-004](ADR-004-parsing-libraries.md)); on cancel the worker stops
   promptly, leaves staging/source untouched, and emits a cancelled/finished signal.
5. **Threading specifics stay out of the domain.** The pure domain core
   ([ADR-002](ADR-002-hexagonal-architecture.md)) knows nothing of Qt or threads; it exposes
   chunked, cancellable operations (e.g., the rule engine iterating chunks). The `Worker`/
   `TaskManager` (infrastructure/application) wrap them with Qt signals. The domain only sees a
   `CancelToken`-like abstraction, not `QThread`.
6. **Data ownership:** the `Dataset` is operated on within the worker; results handed to the main
   thread are immutable batches (`list[Issue]`) or value results — avoiding shared-mutable-state
   races. Staging/Apply transitions are serialized through the `TaskManager` back onto the main
   thread.

### Why not "more parallelism" by default

CPython's GIL limits CPU-bound thread parallelism. We accept this because:

- much of the load is **I/O-bound streaming** (parsing/exporting), where threads overlap I/O well;
- the **native libraries release the GIL** for heavy work (pyarrow/numpy/lxml operate largely in
  C), giving real concurrency during the hot loops;
- the **primary goal is UI responsiveness**, not maximal throughput — one worker off the main
  thread already achieves a non-freezing UI.

CPU-bound rule engines that need true parallelism can opt into a bounded worker/process pool
**inside the worker** (see Alternatives/Future) without changing the UI-facing model.

## Consequences

**Positive**

- **Responsive UI:** all heavy work is off the main thread; painting/interaction stay fluid; the
  "no freeze on 1M rows" and "first issues < 2s" targets are achievable
  ([../07-quality/02-performance-and-benchmarks.md](../07-quality/02-performance-and-benchmarks.md)).
- **Incremental UX:** `issuesBatch` streaming fills the issues panel progressively rather than
  after a long blocking pass.
- **Idiomatic & safe with Qt:** signal/slot queued connections respect Qt's main-thread rule;
  no manual locking of GUI objects.
- **Clean cancellation:** chunk-boundary token checks give prompt, safe cancellation that never
  mutates the source file or half-commits staging.
- **Architecture-aligned:** threading lives in infrastructure/application; the domain stays pure
  ([ADR-002](ADR-002-hexagonal-architecture.md)).

**Negative / trade-offs**

- **GIL ceiling on CPU-bound pure-Python rules:** threads don't give true multi-core speedup for
  pure-Python hot loops; mitigated by native-lib GIL release and optional pools later.
- **Concurrency complexity:** worker lifecycle, thread teardown, and signal wiring must be done
  carefully (the `TaskManager` centralizes this to avoid leaks/races).
- **Marshaling cost:** batching issues across the thread boundary adds overhead vs. in-thread;
  acceptable and necessary for safety/UX, tuned via batch size.
- **Care with object affinity:** Qt objects created in a worker must not be touched from the main
  thread and vice-versa; enforced by convention + the worker pattern.

**Neutral**

- Cancellation tokens and chunked operations were already required by the streaming/large-file
  strategy ([ADR-004](ADR-004-parsing-libraries.md),
  [../02-architecture/06-large-file-streaming.md](../02-architecture/06-large-file-streaming.md)),
  so this model reuses the same seams.

## Alternatives considered

| Alternative | Why rejected (as the primary model) |
|-------------|-------------------------------------|
| **All work on the main thread** | Freezes the GUI on large files — violates the core responsiveness requirement. Non-starter. |
| **`asyncio` / async event loop** | Great for high-concurrency I/O, but: integrating an asyncio loop with the Qt event loop adds complexity (qasync), our libraries (pandas/pyarrow/openpyxl/lxml/xlrd) are largely **synchronous/blocking**, and async gives no help for CPU-bound rule work. The QThread + signals model is more natural for Qt and our sync libs. |
| **`multiprocessing` / process pool as the default** | True multi-core, sidesteps the GIL, but **serializing the large in-memory `Dataset` (Arrow) across process boundaries is expensive**, complicates cancellation, staging, and shared state, and bloats memory. Reserved as an **opt-in, in-worker** acceleration for specific CPU-bound dataset-level rules (Arrow/IPC zero-copy or memory-mapping can reduce transfer cost) — a Future optimization, not the UI model. |
| **`QThreadPool` + `QRunnable`** | Good for many short fire-and-forget tasks, but our tasks are long-lived, stateful, cancellable, and emit streaming progress/results — the `Worker`+`QThread`+`TaskManager` model expresses lifecycle and cancellation more clearly. May be used for small ancillary jobs. |
| **`concurrent.futures.ThreadPoolExecutor` driving UI updates directly** | Would still need Qt signals to touch the GUI; reinvents what `TaskManager` provides; less integrated with Qt's lifecycle. |

This ADR is a **locked decision**. Additional parallelism (process/thread pools) may be introduced
**inside** workers for CPU-bound stages without changing the main-thread + signals UI contract.
