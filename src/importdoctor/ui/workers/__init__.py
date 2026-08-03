"""UI-side background threading: the Worker pattern and the TaskManager.

Bridges Qt (``QThread``/signals) to the Qt-free application services, keeping the hexagonal
rule intact — services receive plain ``on_progress``/``on_batch`` callables and a
``CancellationToken``; the worker adapts those to Qt signals. See
``docs/02-architecture/05-concurrency-and-threading.md``.
"""

from importdoctor.ui.workers.service_workers import (
    DedupWorker,
    ExportWorker,
    ParseWorker,
    ValidateWorker,
)
from importdoctor.ui.workers.task_manager import TaskHandle, TaskManager
from importdoctor.ui.workers.worker import CallableWorker, Worker

__all__ = [
    "CallableWorker",
    "DedupWorker",
    "ExportWorker",
    "ParseWorker",
    "TaskHandle",
    "TaskManager",
    "ValidateWorker",
    "Worker",
]
