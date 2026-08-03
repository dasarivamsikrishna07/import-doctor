# Background Task Manager (UI)

**Document:** 05-ui-ux/08-background-tasks.md
**Status:** Draft v1.0 (thin-spec, implemented Module 32)
**Last updated:** 2026-08-03
**Related:** [../02-architecture/05-concurrency-and-threading.md](../02-architecture/05-concurrency-and-threading.md), [01-ui-architecture.md](01-ui-architecture.md), [../RECONCILIATIONS.md](../RECONCILIATIONS.md)

## Purpose

A UI surface over the existing `TaskManager` (concurrency doc §5): show active background jobs
(parse / validate / fix / export / dedup), their kind and id, and let the user cancel one or all.
It adds **no new concurrency logic** — it observes the task manager's signals and calls its cancel
API. Thin-spec module — recorded in [`../RECONCILIATIONS.md`](../RECONCILIATIONS.md) (#15).

## Model

- `TaskCenter` (`ui/views/task_center.py`) takes a `TaskManager` and renders `manager.active()`.
- It refreshes on `taskStarted` / `taskFinished` / `taskFailed`.
- "Cancel selected" calls `manager.cancel(id)`; "Cancel all" calls `manager.cancel_all()`.
- `active_count()` exposes the current list size for tests/status.

## Behavior

- Empty state shows "No background tasks running" and disables the cancel buttons.
- Cancellation is cooperative (the worker stops at its next token check); the row disappears when
  the task reaches its terminal signal.

## Out of scope (future)

Per-task progress bars, queue/priority display, and task history are deferred; the `TaskHandle`
already carries what a richer view would need.
