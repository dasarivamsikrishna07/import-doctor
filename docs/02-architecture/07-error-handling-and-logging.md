# Error Handling and Logging

**Document:** 02-architecture/07-error-handling-and-logging.md
**Status:** Draft v1.0
**Last updated:** 2026-06-28
**Related:** [05-concurrency-and-threading.md](05-concurrency-and-threading.md), [03-application-services.md](03-application-services.md), [08-crash-recovery.md](08-crash-recovery.md), [11-security-and-privacy.md](11-security-and-privacy.md), [../04-plugins/03-plugin-lifecycle-and-security.md](../04-plugins/03-plugin-lifecycle-and-security.md)

## Purpose
This document defines how Import Doctor represents, propagates, surfaces, and records errors. It
specifies a typed domain-exception hierarchy, the worker→service→UI propagation path, the split
between plain-language user dialogs and detailed local logs, the logging architecture (stdlib
`logging`, rotating file handler, OS log directory, levels, structured context), the strict
no-telemetry/no-network stance, and the local crash-report mechanism.

## Table of Contents
1. [Principles](#1-principles)
2. [Typed exception hierarchy](#2-typed-exception-hierarchy)
3. [Error propagation path](#3-error-propagation-path)
4. [User-facing errors vs logs](#4-user-facing-errors-vs-logs)
5. [Error-to-dialog mapping](#5-error-to-dialog-mapping)
6. [Logging architecture](#6-logging-architecture)
7. [Structured context](#7-structured-context)
8. [Crash reports](#8-crash-reports)
9. [No telemetry / no network](#9-no-telemetry--no-network)
10. [Edge cases](#10-edge-cases)
11. [Open questions / Future](#11-open-questions--future)

---

## 1. Principles

1. **Typed errors, not strings.** Every recoverable failure is a subclass of `AppError`. Callers
   discriminate by type, not by parsing messages.
2. **Plain language to users; full detail to logs.** Users never see a raw traceback. A dialog
   states what happened, why, and what to do; the log holds the stack trace and context.
3. **Fail soft.** One bad file, one bad rule, one bad plugin must not crash the app. Failures are
   contained at the nearest service boundary.
4. **Errors carry context.** Each `AppError` carries a stable `code`, a user message, a remediation
   hint, and a `context` dict.
5. **Offline & private.** No error or log ever leaves the machine. No network reporting.

---

## 2. Typed exception hierarchy

Defined in `domain/errors.py` (pure Python — no Qt, no I/O imports). Infrastructure/application
raise these; the UI catches and renders them.

```python
# domain/errors.py (illustrative)
class AppError(Exception):
    code: str                    # stable machine code, e.g. "PARSE_DIALECT"
    user_message: str            # plain-language, shown in dialogs
    remediation: str | None      # actionable next step
    context: dict[str, object]   # structured, logged (sanitized — no raw cell data by default)
    cause_tb: str | None         # traceback captured at catch point (for cross-thread logging)
    severity: "ErrorSeverity"    # RECOVERABLE | FATAL_TO_OPERATION | FATAL_TO_APP

class OperationCancelled(AppError): ...      # not really an error; clean terminal state
class UnexpectedError(AppError): ...         # wraps any non-AppError exception

# --- Input / parsing ---
class ParseError(AppError): ...              # malformed/truncated content
class UnsupportedFormatError(ParseError): ...# format/extension not handled
class EncodingError(ParseError): ...         # charset detect/decoding failure
class FileAccessError(AppError): ...         # not found / locked / permission denied

# --- Engine ---
class ValidationError(AppError): ...         # rule engine failure (not a data *issue*)
class RuleExecutionError(ValidationError): ...# a single rule threw; isolated
class SchemaError(AppError): ...             # invalid/incompatible schema definition
class FixError(AppError): ...                # a fix could not be applied/reverted
class DedupError(AppError): ...

# --- Output ---
class ExportError(AppError): ...
class DiskSpillError(AppError): ...          # spill/cache write failure (see streaming doc)

# --- Plugins / persistence ---
class PluginError(AppError): ...             # discovery/load/manifest/api-version/runtime
class ConfigError(AppError): ...
class SessionError(AppError): ...            # load/save/restore of a Session
class LicenseError(AppError): ...            # invalid/expired/tampered license file
```

> Distinction: a **data `Issue`** (a problem found *in the data*) is NOT an exception — it is a
> domain value emitted by rules. Exceptions represent failures of the *program* to do its job.

Each concrete error type fixes its `code` and default `user_message`/`remediation`. Example:

```python
class EncodingError(ParseError):
    code = "PARSE_ENCODING"
    default_user_message = "We couldn't read this file's text encoding."
    default_remediation  = "Try re-saving the file as UTF-8, or pick an encoding manually."
```

---

## 3. Error propagation path

Errors flow inward-to-outward along the hexagonal layers, with the **service boundary** as the
catch-and-classify point and the **UI** as the render point. Background work adds a thread hop
(see [05-concurrency-and-threading.md](05-concurrency-and-threading.md)).

```
infrastructure adapter (parser/exporter/plugin)
    │  raises low-level lib error (e.g. UnicodeDecodeError, lxml.XMLSyntaxError)
    ▼
adapter wraps it into a typed AppError (preserving __cause__)         [translate here]
    ▼
application service let it propagate OR catches to add context / recover partially
    ▼
Worker.run (worker thread): except AppError -> capture traceback -> failed.emit(error)
    │                       except Exception -> UnexpectedError.wrap(e) -> failed.emit
    ▼  (Qt queued signal -> main thread)
UI slot _on_failed(error):  log full detail  +  show plain-language dialog
```

Rules:
- **Translate at the boundary.** Library-specific exceptions are converted to `AppError` subtypes
  in the adapter that owns that library, never leaking `lxml`/`openpyxl`/`pyarrow` exception types
  outward.
- **Capture traceback where it is caught**, because exceptions don't cross threads. `Worker.run`
  stores `traceback.format_exc()` into `error.cause_tb` so the main thread can log it.
- **Partial recovery** is a service decision: e.g. a truncated JSON file yields parsed rows plus a
  `ParseError` marked `RECOVERABLE`; the UI offers "open partial".
- **Synchronous (non-worker) paths** (small/quick operations called directly from the UI) use a
  shared `@guard_ui` decorator/try-block around the service call that performs the same
  log-and-dialog handling.

### Rule and plugin isolation
- A single rule that throws is caught by the engine, converted to `RuleExecutionError`, logged,
  and that rule is skipped for the run (recorded in `RuleResult` as `errored`); other rules
  continue. The user sees a non-blocking notice, not a crash.
- A plugin that throws during load/init is isolated (see
  [../04-plugins/03-plugin-lifecycle-and-security.md](../04-plugins/03-plugin-lifecycle-and-security.md)):
  the plugin is disabled, a `PluginError` is logged, and the app continues with built-ins.

### Global safety nets
- `sys.excepthook` and `threading.excepthook` are installed in `main.py` to catch anything that
  escaped: log at CRITICAL, write a crash report (§8), show the generic crash dialog, and attempt a
  crash-recovery autosave flush (see [08-crash-recovery.md](08-crash-recovery.md)) before exit.
- A Qt message handler (`qInstallMessageHandler`) routes Qt's own warnings into the logging system.

---

## 4. User-facing errors vs logs

| Aspect | User dialog | Log / crash report |
|---|---|---|
| Audience | Accountant, HR admin (non-technical) | Support / developer (with user consent to share file) |
| Content | What happened, why, what to do next | Code, message, traceback, structured context |
| Tone | Plain language, no jargon, no stack trace | Precise, technical |
| Identifiers | Friendly + an error `code` for support | Full `code`, correlation id, versions |
| Data | Never shows raw cell values | Context sanitized; raw data excluded by default |

A representative dialog:

> **Couldn't open “Q2-payroll.csv”**
> The file's text encoding wasn't recognized, so some characters may be unreadable.
> **What you can try:** Re-save the file as UTF-8, or choose an encoding in the import options.
> *(Error code: PARSE_ENCODING — details saved to the log.)*
> [ Choose encoding… ]  [ View log ]  [ Cancel ]

---

## 5. Error-to-dialog mapping

A single `ErrorPresenter` (in `ui/`) maps `AppError` → dialog spec. It uses the error's
`code`/`user_message`/`remediation` and chooses dialog affordances by type.

| Error | Dialog kind | Primary actions |
|---|---|---|
| `OperationCancelled` | none (toast "Cancelled") | — |
| `FileAccessError` | warning | Retry, Choose another file |
| `UnsupportedFormatError` | info | See supported formats, Cancel |
| `EncodingError` / `ParseError` | warning | Choose encoding/options, Open partial (if recoverable), Cancel |
| `SchemaError` | warning | Edit schema, Cancel |
| `RuleExecutionError` | non-blocking notice | View log |
| `FixError` | warning | Undo, View log |
| `ExportError` / `DiskSpillError` | error | Choose location, Retry, View log |
| `PluginError` | non-blocking notice | Open plugin manager, View log |
| `LicenseError` | modal | Enter license, Continue trial/Free, Buy |
| `SessionError` | warning | Start fresh, Restore from autosave |
| `UnexpectedError` / uncaught | crash dialog | View report, Save report, Restart |

All dialogs offer **View log** which opens the log directory (§6). No "Send report" button exists
(no network).

---

## 6. Logging architecture

Standard library `logging`, configured once in `main.py` before the UI starts. No third-party
logging service; no network handlers.

**Loggers.** Hierarchical, by package: `importdoctor`, `importdoctor.parsers`,
`importdoctor.engine`, `importdoctor.ui`, `importdoctor.plugins`, etc. Libraries' loggers
(`openpyxl`, `lxml`, `urllib3` if present for update check) are constrained to WARNING+.

**Handlers.**
1. `RotatingFileHandler` writing to the OS user-data **log** directory:
   - Windows: `%LOCALAPPDATA%\ImportDoctor\logs\`
   - macOS: `~/Library/Logs/ImportDoctor/`
   - Linux: `${XDG_STATE_HOME:-~/.local/state}/ImportDoctor/logs/`
   - File: `import-doctor.log`, `maxBytes = 5 MiB`, `backupCount = 5` (rotates to `.1`…`.5`).
2. Console/`StreamHandler` only in dev/`--debug` runs.
3. **No** `SocketHandler`/`HTTPHandler`/SMTP — enforced (see §9).

**Levels.** Default file level `INFO`; configurable via `ConfigStore` key `logging.level`
(DEBUG/INFO/WARNING/ERROR) and a `--debug` CLI flag. DEBUG adds chunk-level timing and plan
details; it never logs raw cell contents.

**Format.** Plain text, one record per line, with a JSON tail for structured context:
```
2026-06-28 14:03:22,114 INFO  importdoctor.engine [val-7f3a] validate.start rows=1000000 profile="HR default" {"document_id":"d-12","chunk_size":65536}
```
A `correlation id` (per task/operation) ties together all records for one user action and matches
the id shown in dialogs/crash reports.

```python
# infrastructure/logging_setup.py (illustrative)
def configure_logging(log_dir: Path, level: str, debug: bool) -> None:
    handler = RotatingFileHandler(log_dir / "import-doctor.log",
                                  maxBytes=5*1024*1024, backupCount=5, encoding="utf-8")
    handler.setFormatter(ContextFormatter())          # appends sanitized JSON context
    root = logging.getLogger("importdoctor")
    root.setLevel(level)
    root.addHandler(handler)
    if debug:
        root.addHandler(logging.StreamHandler())
    # No network handlers — ever.
```

The `Logger` domain port (see brief) abstracts logging for `application/`/`domain/` so they don't
import stdlib `logging` directly:

```python
# domain/ports.py (excerpt)
class Logger(Protocol):
    def debug(self, event: str, **ctx: object) -> None: ...
    def info(self, event: str, **ctx: object) -> None: ...
    def warning(self, event: str, **ctx: object) -> None: ...
    def error(self, event: str, exc: BaseException | None = None, **ctx: object) -> None: ...
    def with_context(self, **ctx: object) -> "Logger": ...   # bind correlation id, document id
```

The infrastructure adapter binds this to stdlib `logging`.

---

## 7. Structured context

Every log record can carry structured key/value context, bound progressively:
- **Session/app scope:** app version, OS, build, schema/config versions.
- **Operation scope:** correlation id, task kind, document id, file size/row count.
- **Event scope:** rule id, chunk index, durations, counts.

**Sanitization is mandatory.** Context must not contain raw cell values, full file paths beyond the
filename (configurable), license keys, or any PII by default. A `ContextSanitizer` strips/whitelists
keys before they reach the handler. Filenames are logged; directories may be redacted per the
`privacy.redact_paths` config. See [11-security-and-privacy.md](11-security-and-privacy.md).

---

## 8. Crash reports

When an unexpected/fatal error reaches a global safety net (§3), a **local** crash report is
written. Nothing is transmitted.

- **Location:** `<log dir>/crashes/crash-<UTC timestamp>-<correlation id>.txt` (sibling of the log).
- **Contents:** error code/message, full traceback, app/OS/Python/Qt versions, active operation and
  correlation id, enabled plugins + versions, recent log tail (last N lines), sanitized context.
- **Excludes:** the user's data, file contents, license key, absolute home paths (redacted).
- **UX:** the crash dialog offers *View report* and *Save report…* (copy to a user-chosen location
  so they may e-mail it to support manually). There is no automatic upload.
- **Coordination with recovery:** before exiting on a fatal crash, the app attempts one final
  autosave flush of the session + applied-fix journal (best-effort) so restart can offer restore —
  see [08-crash-recovery.md](08-crash-recovery.md).
- **Retention:** crash reports rotate/prune to the most recent 20.

```python
def write_crash_report(err: BaseException, ctx: dict) -> Path: ...
```

---

## 9. No telemetry / no network

A core product guarantee (see [11-security-and-privacy.md](11-security-and-privacy.md)):

- The logging configuration installs **no** network-capable handlers, and a unit test asserts that
  no handler in the tree is a `SocketHandler`/`HTTPHandler`/SMTP handler.
- No usage analytics, no error-reporting SaaS, no "phone home".
- The **only** optional outbound call in the whole app is the user-controllable signed
  update-check (see [../08-delivery/02-auto-update.md](../08-delivery/02-auto-update.md)); it is not
  part of error handling and never transmits logs or data.
- Crash reports and logs stay on disk until the user deletes or chooses to share them manually.

---

## 10. Edge cases

| Scenario | Handling |
|---|---|
| Log directory not writable | Fall back to OS temp dir; surface a one-time warning; never block app start. |
| Disk full during logging | Logging degrades gracefully (handler swallows its own I/O errors via `logging.raiseExceptions=False` in prod). |
| Error during error handling (presenter throws) | Last-resort minimal dialog + CRITICAL log; never recurse. |
| Exception in a worker before token check | Caught by `Worker.run`, surfaced via `failed`. |
| Many identical rule errors | De-duplicated in the dialog ("Rule X failed on 1,204 rows"); each logged once with a count. |
| Sensitive data accidentally in `context` | Sanitizer whitelist blocks unknown keys from being logged at INFO+; DEBUG may include more but still excludes cell values. |

---

## 11. Open questions / Future

- **Optional, explicit, opt-in** "export diagnostics bundle" (zip of logs + last crash) that the
  user manually saves — still no automatic transmission.
- **Per-document log files** for very long sessions.
- **Structured log viewer** inside the app (filter by correlation id/level).
- **Localized** user messages (ties to `locale` config — see [10-configuration.md](10-configuration.md)).
