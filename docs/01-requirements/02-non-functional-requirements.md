# Non-Functional Requirements

**Document:** 01-requirements/02-non-functional-requirements.md
**Status:** Draft v1.0
**Last updated:** 2026-06-28
**Related:** [01-functional-requirements.md](01-functional-requirements.md), [03-supported-formats.md](03-supported-formats.md), [../02-architecture/05-concurrency-and-threading.md](../02-architecture/05-concurrency-and-threading.md), [../02-architecture/06-large-file-streaming.md](../02-architecture/06-large-file-streaming.md), [../02-architecture/11-security-and-privacy.md](../02-architecture/11-security-and-privacy.md), [../07-quality/02-performance-and-benchmarks.md](../07-quality/02-performance-and-benchmarks.md)

## Purpose

This document defines the non-functional requirements (NFR) — the quality attributes and constraints — for **Import Doctor**. Each NFR has an identifier (`NFR-###`), a precise statement, and **measurable** acceptance criteria so conformance can be verified in CI or manual QA. These constraints are binding on the architecture ([`../02-architecture/`](../02-architecture/01-architecture-overview.md)) and verified by the quality plan ([`../07-quality/`](../07-quality/01-testing-strategy.md)).

## Conventions

- RFC 2119 keywords. Every NFR states a **target metric** and a **verification method**.
- Reference performance corpus: a canonical **1,000,000-row / ~500 MB** CSV plus per-format fixtures, defined in [`../07-quality/02-performance-and-benchmarks.md`](../07-quality/02-performance-and-benchmarks.md).
- Reference hardware baseline: a mid-range 2021-era laptop — 4 physical cores, 16 GB RAM, SATA SSD — unless stated otherwise.

## Table of Contents

1. [Performance](#1-performance)
2. [Scalability](#2-scalability)
3. [Memory Bounds](#3-memory-bounds)
4. [Responsiveness](#4-responsiveness)
5. [Reliability](#5-reliability)
6. [Crash Recovery Guarantees](#6-crash-recovery-guarantees)
7. [Security](#7-security)
8. [Privacy & Offline Guarantee](#8-privacy--offline-guarantee)
9. [Portability & Cross-Platform](#9-portability--cross-platform)
10. [Maintainability](#10-maintainability)
11. [Testability](#11-testability)
12. [Accessibility](#12-accessibility)
13. [Internationalization Readiness](#13-internationalization-readiness)
14. [Observability (Local Logging)](#14-observability-local-logging)
15. [Packaging & Footprint](#15-packaging--footprint)
16. [Determinism](#16-determinism)
17. [Quality-Attribute Summary](#17-quality-attribute-summary)

---

## 1. Performance

Targets per the locked brief; tracked as CI benchmarks ([`../07-quality/02-performance-and-benchmarks.md`](../07-quality/02-performance-and-benchmarks.md)).

| ID | Statement | Target / Acceptance criterion |
|----|-----------|-------------------------------|
| NFR-001 | The application MUST open and validate a 1M-row / ~500MB file without freezing the UI. | On the baseline machine, full parse + validate of the reference corpus completes with the UI remaining interactive throughout (frame/event-loop stalls < 100ms, see [NFR-010](#4-responsiveness)). |
| NFR-002 | First validation issues MUST be visible to the user quickly. | First `issuesBatch` rendered in the Issue Explorer in **< 2s** after validation start on the reference corpus. |
| NFR-003 | The grid MUST become interactive before full load completes. | First data rows render in **< 1s** after import start; scrolling is available before parse completes. |
| NFR-004 | Background work (parse/validate/fix/export) MUST report progress at a usable cadence. | Progress signal emitted at least every 250ms or per chunk, whichever is sooner. |
| NFR-005 | Bulk fix and export MUST scale roughly linearly with affected rows. | Time per 100k affected cells stays within ±25% across dataset sizes (regression gate in CI). |
| NFR-006 | Cancellation MUST take effect promptly. | A cancel request stops work within **< 500ms** (checked cooperatively between chunks). |

**Verification:** automated benchmarks on the reference corpus run in CI with regression thresholds; results recorded per release in [`../07-quality/02-performance-and-benchmarks.md`](../07-quality/02-performance-and-benchmarks.md).

---

## 2. Scalability

| ID | Statement | Target / Acceptance criterion |
|----|-----------|-------------------------------|
| NFR-007 | The architecture MUST handle datasets larger than the reference corpus via streaming/chunking, degrading gracefully (time scales, not failure). | A 5M-row / ~2.5GB CSV imports and validates without out-of-memory error; throughput stays within a documented band. |
| NFR-008 | Wide datasets MUST be supported. | Datasets with up to 1,000 columns parse and render with column virtualization where applicable. |
| NFR-009 | The application MUST use available CPU cores for parallelizable work without violating the single-UI-thread rule. | Chunk-parallel validation utilizes multiple worker threads; UI thread does no heavy compute (see [`../02-architecture/05-concurrency-and-threading.md`](../02-architecture/05-concurrency-and-threading.md)). |

**Verification:** large-corpus soak test; thread-utilization profiling.

---

## 3. Memory Bounds

| ID | Statement | Target / Acceptance criterion |
|----|-----------|-------------------------------|
| NFR-010 | Memory usage MUST be bounded and not proportional to full file size for streaming operations. | Peak RSS during parse/validate/export of the reference corpus stays below a configurable ceiling (default target: **≤ 2 GB** over baseline). |
| NFR-011 | The in-memory `Dataset` MUST use Arrow-backed columnar storage; very large files MUST spill or memory-map rather than fully residing in RAM. | Loading a file larger than available RAM succeeds via spill/mmap without OOM. |
| NFR-012 | Memory MUST be released promptly when a session/dataset is closed. | RSS returns to within 10% of idle baseline within 5s of closing a large session (no unbounded growth across open/close cycles). |

**Verification:** memory profiling (`tracemalloc` / RSS sampling) in benchmark harness; open/close leak test.

---

## 4. Responsiveness

| ID | Statement | Target / Acceptance criterion |
|----|-----------|-------------------------------|
| NFR-013 | The Qt UI thread MUST never block on long-running work; all such work runs on `QThread` workers. | No synchronous I/O/compute > 50ms on the main thread (enforced by a UI-thread watchdog in debug builds). |
| NFR-014 | UI interactions MUST feel immediate. | Common interactions (selection, scroll, filter apply, theme switch) respond within **< 100ms** perceived latency on the baseline machine. |
| NFR-015 | Incremental result streaming MUST keep the UI populated during long operations. | Issue batches and grid rows appear progressively, never as a single end-of-run dump. |

**Verification:** pytest-qt interaction timing; main-thread watchdog assertions in tests.

---

## 5. Reliability

| ID | Statement | Target / Acceptance criterion |
|----|-----------|-------------------------------|
| NFR-016 | Malformed input MUST NOT crash the application; it is surfaced as typed, plain-language errors/issues. | Fuzzed/corrupt files of each format produce handled errors, never an unhandled exception dialog or process crash (fuzz test suite). |
| NFR-017 | A single failing rule or plugin MUST NOT abort validation or crash the app (failure isolation). | Fault-injected rule/plugin yields a degraded-component notice; all other components continue (see [FR-067](01-functional-requirements.md#4-rule-engine), [FR-284](01-functional-requirements.md#15-plugins--sdk)). |
| NFR-018 | The original source file MUST never be corrupted or modified. | Source file hash unchanged across all operations (golden-file invariant test, ties to [FR-004](01-functional-requirements.md#1-import)). |
| NFR-019 | All file writes (export, session, autosave) MUST be atomic. | Interrupting any write leaves either the prior valid file or the complete new file, never a partial file (fault-injection test). |
| NFR-020 | Errors MUST be surfaced as actionable, plain-language dialogs; raw stack traces go only to the log. | No user-facing dialog contains a Python traceback (UI review + automated dialog scan). |

**Verification:** fuzzing, fault injection, golden-file invariants (see [`../02-architecture/07-error-handling-and-logging.md`](../02-architecture/07-error-handling-and-logging.md)).

---

## 6. Crash Recovery Guarantees

Ties to [`../02-architecture/08-crash-recovery.md`](../02-architecture/08-crash-recovery.md) and [FR-240…245](01-functional-requirements.md#13-crash-recovery).

| ID | Statement | Target / Acceptance criterion |
|----|-----------|-------------------------------|
| NFR-021 | After an abnormal exit, the user MUST be able to recover to the last committed transaction. | Killing the process and relaunching restores state up to and including the last committed fix (no committed work lost). |
| NFR-022 | Autosave MUST occur periodically and on each committed transaction, written atomically. | Autosave interval ≤ 30s (configurable) and on every commit; recovery file is always loadable (atomic temp+rename verified). |
| NFR-023 | Recovery MUST be deterministic. | The recovered state equals the pre-crash committed state byte-for-byte in serialized form (see [NFR-035](#16-determinism)). |
| NFR-024 | Recovery data MUST stay within the user-data dir and respect retention bounds. | No recovery artifacts written outside the OS user-data dir; retention rotates per policy. |

**Verification:** crash-recovery integration tests with `SIGKILL` injection.

---

## 7. Security

See [`../02-architecture/11-security-and-privacy.md`](../02-architecture/11-security-and-privacy.md), [`../04-plugins/03-plugin-lifecycle-and-security.md`](../04-plugins/03-plugin-lifecycle-and-security.md), [`../08-delivery/03-licensing.md`](../08-delivery/03-licensing.md).

| ID | Statement | Target / Acceptance criterion |
|----|-----------|-------------------------------|
| NFR-025 | The application MUST NOT execute untrusted data as code; parsers must be safe against injection (e.g., no formula execution, safe XML). | XML parsing disables external entity resolution / DTD expansion (XXE-safe via `lxml` hardened options); spreadsheet formulas are read as values, never evaluated. |
| NFR-026 | Plugins MUST run under a declared permissions model; network is blocked by default. | A plugin without declared network permission cannot make outbound connections (enforced + tested). |
| NFR-027 | Auto-update and licensing MUST use asymmetric signature verification. | Update manifests/artifacts and license files are rejected if signature verification fails (negative tests). |
| NFR-028 | No secrets or PII MUST be transmitted off-machine. | Network monitor confirms zero data egress in normal operation (see [NFR-029](#8-privacy--offline-guarantee)). |

**Verification:** XXE/formula-injection security tests; signature negative tests; [`../07-quality/01-testing-strategy.md`](../07-quality/01-testing-strategy.md) security suite.

---

## 8. Privacy & Offline Guarantee

| ID | Statement | Target / Acceptance criterion |
|----|-----------|-------------------------------|
| NFR-029 | User data MUST never leave the machine; the core MUST operate fully offline. | With networking monitored, no outbound connection occurs during import/validate/fix/export/session operations. |
| NFR-030 | The ONLY optional network call (auto-update check) MUST be user-controllable and disablable, and MUST never transmit user data. | Update check sends only version metadata; disabling it yields zero network calls (ties to [FR-365](01-functional-requirements.md#19-configuration)). |
| NFR-031 | No telemetry MUST be collected or transmitted by default. | No analytics endpoints in the binary; static analysis + network test confirm absence. |
| NFR-032 | Crash reports MUST be written locally only. | Crash/log files reside under the user-data/log dir; nothing is uploaded automatically. |

**Verification:** offline network-isolation test (run with network namespace blocked); binary egress audit.

---

## 9. Portability & Cross-Platform

| ID | Statement | Target / Acceptance criterion |
|----|-----------|-------------------------------|
| NFR-033 | The application MUST run on Windows 10/11 (x64), macOS (Apple Silicon + Intel), and mainstream Linux (x64) via the documented packaging (see [`../08-delivery/01-packaging-and-distribution.md`](../08-delivery/01-packaging-and-distribution.md)). | Smoke test of the core workflow passes on all three platforms in CI. |
| NFR-034 | All filesystem paths, user-data dirs, line endings, and encodings MUST be handled platform-correctly. | User-data/log/config resolve to the OS-appropriate locations on each platform; CRLF/LF preserved/normalized per export options. |
| NFR-035 | No platform-specific code MUST leak into `domain/`; platform specifics are confined to `infrastructure/`/adapters. | Import-lint passes; domain layer has zero OS/Qt imports (ties to [NFR-038](#10-maintainability)). |

**Verification:** cross-platform CI matrix; path/locale tests.

---

## 10. Maintainability

| ID | Statement | Target / Acceptance criterion |
|----|-----------|-------------------------------|
| NFR-036 | The codebase MUST follow hexagonal architecture with the inward-only dependency rule (see [ADR-002](../09-adr/ADR-002-hexagonal-architecture.md)). | Import-lint test fails the build on any layering violation (`domain/` importing Qt/pandas/I/O, etc.). |
| NFR-037 | All code MUST be fully type-hinted and pass `mypy --strict`. | `mypy --strict` runs clean in CI on the whole codebase. |
| NFR-038 | The `domain/` layer MUST import nothing heavy (no Qt, pandas, I/O, file/network). | Verified by import-lint; domain unit tests run with no heavy deps installed. |
| NFR-039 | Code MUST conform to documented coding standards and lint/format gates. | `ruff`/formatter and standards in [`../06-development/02-coding-standards.md`](../06-development/02-coding-standards.md) pass in CI. |
| NFR-040 | New rules/fixers/parsers/exporters MUST be addable without modifying the core (open/closed via registry + entry points). | Adding a built-in rule requires only a new module + `@register`; no core edits (demonstrated in [`../04-plugins/04-example-plugins.md`](../04-plugins/04-example-plugins.md)). |

**Verification:** CI gates (import-lint, mypy, ruff); architecture conformance tests.

---

## 11. Testability

| ID | Statement | Target / Acceptance criterion |
|----|-----------|-------------------------------|
| NFR-041 | Ports MUST be substitutable with fakes for service-level testing. | Application services are tested against fake `Parser`/`Exporter`/`SessionStore`/etc. with no real I/O. |
| NFR-042 | Each format MUST have golden-file regression tests (dirty input → expected clean output). | A golden corpus exists per format and runs in CI (see [`../07-quality/01-testing-strategy.md`](../07-quality/01-testing-strategy.md)). |
| NFR-043 | Coverage targets MUST be met: high for domain/services, smoke for UI. | Coverage gate: domain ≥ 90%, application services ≥ 85%, UI smoke present (configurable thresholds enforced in CI). |
| NFR-044 | UI MUST be testable with pytest-qt. | Key UI flows have pytest-qt tests that run headless in CI. |
| NFR-045 | Determinism MUST be testable via repeatable runs. | Re-running validation/fix produces byte-identical serialized results (ties to [NFR-035 determinism](#16-determinism)). |

**Verification:** CI coverage report; golden-file diff; fake-port service tests.

---

## 12. Accessibility

See [`../05-ui-ux/05-accessibility.md`](../05-ui-ux/05-accessibility.md).

| ID | Statement | Target / Acceptance criterion |
|----|-----------|-------------------------------|
| NFR-046 | The application MUST be fully keyboard-operable with a logical focus order. | Every command/workflow reachable without a mouse (keyboard-only audit, ties to [FR-340](01-functional-requirements.md#18-keyboard-shortcuts--command-palette)). |
| NFR-047 | All interactive controls MUST expose accessible names/roles for screen readers. | Qt accessibility names/roles set on controls; screen-reader spot-check on each platform. |
| NFR-048 | The UI MUST support high-contrast themes and scalable text/UI. | High-contrast theme available; UI remains usable at 200% scaling without clipping. |
| NFR-049 | Color MUST never be the sole carrier of meaning; severity/fix indicators MUST also use icon/text. | Severity shown by icon + label in addition to colorblind-safe color (design review). |

**Verification:** accessibility audit checklist; high-contrast and scaling tests.

---

## 13. Internationalization Readiness

| ID | Statement | Target / Acceptance criterion |
|----|-----------|-------------------------------|
| NFR-050 | All user-facing strings MUST be externalizable for translation (Qt `tr()` / translation catalogs); no hard-coded concatenated UI strings. | Strings wrapped for translation; a pseudo-localization run shows no missed strings. |
| NFR-051 | The application MUST handle Unicode data end-to-end (parse, display, fix, export). | Files with CJK, RTL, emoji, and combining characters import, render, and export without corruption. |
| NFR-052 | Locale-sensitive parsing (decimal/thousand separators, date formats) MUST be configurable per import. | A European-format file (`1.234,56`, `dd.mm.yyyy`) parses correctly when locale options are set. |
| NFR-053 | The UI layout MUST tolerate text expansion and RTL. | Pseudo-localized (expanded) strings do not truncate critical labels; RTL mirroring does not break layout. |

**Verification:** pseudo-localization build; Unicode round-trip tests. (Shipping translations are Future; readiness is MVP.)

---

## 14. Observability (Local Logging)

See [`../02-architecture/07-error-handling-and-logging.md`](../02-architecture/07-error-handling-and-logging.md).

| ID | Statement | Target / Acceptance criterion |
|----|-----------|-------------------------------|
| NFR-054 | The application MUST log via stdlib `logging` to a rotating file handler in the OS user-data/log dir, with configurable levels. | Logs appear in the correct dir; level configurable; rotation caps total log size. |
| NFR-055 | Logs MUST include structured context (operation, session id, component) for diagnosis. | Log entries carry contextual fields; a captured failure can be traced end-to-end from the log alone. |
| NFR-056 | Logging MUST NOT transmit anything off-machine and MUST avoid logging full sensitive cell values by default. | No network in the log path; sensitive payloads redacted/omitted by default (configurable verbosity for support). |
| NFR-057 | A crash MUST produce a local crash report usable for support. | An unhandled error writes a local crash report with stack + context; no auto-upload (ties to [NFR-032](#8-privacy--offline-guarantee)). |

**Verification:** logging tests; rotation test; redaction test.

---

## 15. Packaging & Footprint

See [`../08-delivery/01-packaging-and-distribution.md`](../08-delivery/01-packaging-and-distribution.md).

| ID | Statement | Target / Acceptance criterion |
|----|-----------|-------------------------------|
| NFR-058 | The application MUST be distributable as a self-contained bundle per platform via PyInstaller (Windows `.exe` + installer, macOS `.app`+DMG notarized, Linux AppImage). | Each platform artifact installs and launches without a pre-installed Python. |
| NFR-059 | Installed footprint and cold-start time MUST be reasonable for a desktop tool. | Installed size target ≤ ~600 MB; cold start to interactive window **< 5s** on the baseline machine. |
| NFR-060 | Both one-folder and one-file packaging variants MUST be documented and producible. | CI produces and smoke-tests both variants. |
| NFR-061 | Windows/macOS artifacts MUST be code-signed/notarized. | Signed/notarized artifacts pass OS gatekeeper checks (manual release verification). |

**Verification:** packaging CI jobs; install/launch smoke per platform.

---

## 16. Determinism

Core product guarantee; see [ADR-001](../09-adr/ADR-001-no-ai-in-core.md).

| ID | Statement | Target / Acceptance criterion |
|----|-----------|-------------------------------|
| NFR-062 | The validation/fix engine MUST be fully deterministic: identical input + identical configuration ⇒ identical issues and fixes, in identical order. | Repeated runs produce byte-identical serialized `Issue`/changeset output (golden-file determinism gate). |
| NFR-063 | No AI/non-deterministic component MUST exist in the core path. | Core has no model/inference/random-without-seed dependency; any AI lives only in an optional out-of-core plugin (ties to [FR-082](01-functional-requirements.md#5-custom-rules), [ADR-001](../09-adr/ADR-001-no-ai-in-core.md)). |
| NFR-064 | Any intentional randomness (e.g., sampling for schema inference) MUST be seeded and reproducible. | Seeded operations reproduce identical output given the same seed (test). |

**Verification:** determinism golden-file suite; dependency audit for non-deterministic libs.

---

## 17. Quality-Attribute Summary

| Attribute | NFR range | Headline target |
|-----------|-----------|-----------------|
| Performance | NFR-001…006 | 1M rows/500MB, first issues < 2s, no UI freeze |
| Scalability | NFR-007…009 | Graceful beyond reference corpus; multi-core |
| Memory bounds | NFR-010…012 | Streaming, peak ≤ ~2GB over baseline, no leaks |
| Responsiveness | NFR-013…015 | UI thread never blocks > 50ms; interactions < 100ms |
| Reliability | NFR-016…020 | No crash on bad input; atomic writes; source never altered |
| Crash recovery | NFR-021…024 | Recover to last committed tx; deterministic; atomic autosave |
| Security | NFR-025…028 | XXE-safe, no formula exec, signed update/license, no egress |
| Privacy/offline | NFR-029…032 | Fully offline; only optional update check; no telemetry |
| Portability | NFR-033…035 | Win/macOS/Linux; no platform leak into domain |
| Maintainability | NFR-036…040 | Hexagonal, mypy --strict, registry extensibility |
| Testability | NFR-041…045 | Fake ports, golden files, coverage gates |
| Accessibility | NFR-046…049 | Keyboard-complete, SR labels, high contrast, scaling |
| i18n readiness | NFR-050…053 | Externalized strings, Unicode, locale parsing |
| Observability | NFR-054…057 | Rotating local logs, structured, local-only crash reports |
| Packaging | NFR-058…061 | Self-contained bundles; signed; < 5s cold start |
| Determinism | NFR-062…064 | Identical input ⇒ identical output; no AI in core |

## Open Questions

- **OQ-NFR-1:** Final numeric memory ceiling (NFR-010) and installed-size cap (NFR-059) to be confirmed against shipped dependency set.
- **OQ-NFR-2:** Whether shipping translations (beyond readiness, NFR-050) enters v1.1 scope.
- **OQ-NFR-3:** Coverage thresholds (NFR-043) — confirm exact percentages with the QA plan in [`../07-quality/01-testing-strategy.md`](../07-quality/01-testing-strategy.md).

## Future

- Shipping localized UI translations.
- GPU/SIMD-accelerated validation passes for very large corpora (must remain deterministic and offline).
- Optional, explicitly opt-in, fully-local AI assist plugin (never in core; NFR-063).
