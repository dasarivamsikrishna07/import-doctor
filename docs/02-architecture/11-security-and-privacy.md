# Security and Privacy

**Document:** 02-architecture/11-security-and-privacy.md
**Status:** Draft v1.0
**Last updated:** 2026-06-28
**Related:** [07-error-handling-and-logging.md](07-error-handling-and-logging.md), [08-crash-recovery.md](08-crash-recovery.md), [10-configuration.md](10-configuration.md), [../03-engine/09-parsers.md](../03-engine/09-parsers.md), [../03-engine/10-export-engine.md](../03-engine/10-export-engine.md), [../04-plugins/03-plugin-lifecycle-and-security.md](../04-plugins/03-plugin-lifecycle-and-security.md), [../08-delivery/02-auto-update.md](../08-delivery/02-auto-update.md), [../08-delivery/03-licensing.md](../08-delivery/03-licensing.md)

## Purpose
Import Doctor's central promise is that **your data never leaves your machine**. This document
specifies how that offline guarantee is enforced, the plugin permission and sandboxing model, file
handling safety (never mutate the source; atomic writes), mitigations for injection attacks specific
to spreadsheet/CSV/XML formats (CSV formula injection, XML external-entity/XXE, macro risks),
license-file integrity, and the privacy of local logs and crash reports.

## Table of Contents
1. [Threat model](#1-threat-model)
2. [Offline guarantee and enforcement](#2-offline-guarantee-and-enforcement)
3. [Data residency and lifecycle](#3-data-residency-and-lifecycle)
4. [File-handling safety](#4-file-handling-safety)
5. [Injection risks and mitigations](#5-injection-risks-and-mitigations)
6. [Plugin permission model and sandboxing](#6-plugin-permission-model-and-sandboxing)
7. [License-file integrity](#7-license-file-integrity)
8. [Update-check security](#8-update-check-security)
9. [Local log and crash-report privacy](#9-local-log-and-crash-report-privacy)
10. [Security checklist](#10-security-checklist)
11. [Open questions / Future](#11-open-questions--future)

---

## 1. Threat model

The target users (accountants, HR/payroll, analysts, ERP consultants) handle highly sensitive data
(salaries, PII, financials). Relevant threats:

| Threat | Concern |
|---|---|
| Data exfiltration | Any network egress of user data — must be impossible by default |
| Malicious input file | Crafted CSV/XLSX/XML that executes code, exfiltrates data, or causes resource exhaustion |
| Source corruption | The tool damaging the user's original file |
| Malicious/buggy plugin | Third-party code reading files or opening network connections |
| Tampered binary/update | Compromised auto-update delivering malware |
| License bypass / tamper | Cracking; but DRM is explicitly not a primary security concern |
| Local data leakage | Logs/crash reports/recovery files leaking PII to disk/support |

Out of scope: defending against an attacker who already has full control of the user's OS account
(they can read the user's files regardless of this app).

---

## 2. Offline guarantee and enforcement

**The core engine performs no network I/O. Ever.** The only optional outbound connection in the
entire application is the user-controllable signed update check (§8).

Enforcement is layered (defense in depth):

1. **Architecture.** `domain/` and `application/` import no networking libraries (enforced by the
   import-lint CI test that guards layer boundaries — see brief). The hexagonal rule means the core
   *cannot* reach a socket.
2. **No network adapters wired.** The composition root (`main.py`) wires no network client into any
   port except the isolated `UpdateChecker` (which is optional and gated by config).
3. **Logging has no network handlers** (asserted by test — see
   [07-error-handling-and-logging.md](07-error-handling-and-logging.md) §9). No telemetry, no
   analytics, no crash upload.
4. **Plugin network gate.** Plugins default to **no network** permission; the master switch
   `plugins/allow_network` is off by default (see §6 and
   [10-configuration.md](10-configuration.md)).
5. **Optional hardening / verification:** a CI/test harness runs the app under a network monitor
   (e.g. blocked egress / `socket` audit hook) asserting zero connections during normal
   parse/validate/fix/export flows. `sys.addaudithook` can be used in hardened builds to detect and
   block `socket.connect` originating outside the sanctioned update module.

```python
# hardened-build guard (illustrative)
def _audit(event: str, args) -> None:
    if event == "socket.connect" and not _in_update_check():
        raise PermissionError("Network access is disabled (offline guarantee).")
sys.addaudithook(_audit)
```

The offline guarantee is a **product guarantee**, surfaced in the UI ("Works fully offline. Your
data never leaves this computer.") and verifiable by the user (the app functions with networking
disabled).

---

## 3. Data residency and lifecycle

All artifacts are local; none are transmitted.

| Artifact | Location | Contains user data? | Lifecycle |
|---|---|---|---|
| Source file | User's chosen path | Yes (read-only to us) | Never modified |
| In-memory `Dataset` | RAM (+ spill/mmap) | Yes | Freed on close; spill deleted on close/clean exit |
| Spill/cache files | OS cache dir | Yes (intermediate) | Deleted on close & clean exit; excluded from backups |
| Session `.iddoc` | User path | **No data** — references + fix journal (old/new values only) | User-managed |
| Recovery autosave | OS data dir | Fix journal (old/new values) | Cleared on clean exit/after restore |
| Logs | OS log dir | No raw cell data (sanitized) | Rotated (5×5 MiB) |
| Crash reports | OS log/crashes | No data (sanitized) | Pruned to last 20 |
| Config | OS config store | Preferences, recent paths | User-managed |
| Exported output | User-chosen path | Yes | User-owned |

Note: session and recovery journals store the *old/new values of changed cells* (needed for
undo/replay). These are local files; for sensitive deployments, encryption of session/recovery
artifacts is a documented Future option (see §11 and crash-recovery doc §12).

---

## 4. File-handling safety

1. **Never mutate the source.** The original file is opened read-only. All edits land in the staging
   layer / `Dataset` overlay (see [06-large-file-streaming.md](06-large-file-streaming.md) §2 and
   [../03-engine/06-fix-engine.md](../03-engine/06-fix-engine.md)). Output always goes to a separate
   file chosen by the user.
2. **Atomic writes** for every file the app writes (exports, sessions, recovery, config):
   temp file + `fsync` + atomic `os.replace` (see [08-crash-recovery.md](08-crash-recovery.md) §6).
   A failed/cancelled write never leaves a half-written file in place; the temp is discarded.
3. **No overwrite without consent.** Export to an existing path prompts; the source path is rejected
   as an export target (cannot overwrite the source).
4. **Path validation.** Reject writing into the source file; resolve symlinks; refuse to follow a
   symlink that redirects an export onto the source. Filenames from untrusted content (e.g. a sheet
   name used as a default filename) are sanitized against path traversal.
5. **Resource limits.** Streaming + spill bound memory; parsers cap pathological inputs
   (huge cells, billion-laughs-style expansion — see §5) to prevent denial-of-service from a
   crafted file.
6. **Temp file permissions.** Spill/recovery/temp files are created with restrictive permissions
   (user-only, `0o600` on POSIX) so other local users can't read intermediate data.

---

## 5. Injection risks and mitigations

Data-quality tools ingest hostile files. Each format carries specific risks.

### 5.1 CSV / spreadsheet formula injection (CSV injection / "DDE")
A cell beginning with `=`, `+`, `-`, `@`, tab, or carriage return can be interpreted as a **formula**
by Excel/Sheets/LibreOffice when the *exported* file is later opened, enabling data exfiltration or
command execution (e.g. `=cmd|'/c calc'!A1`, `=HYPERLINK(...)`, `=WEBSERVICE(...)`).

Mitigations:
- **Import:** values are always treated as inert text/data; Import Doctor never evaluates formulas.
  Cells starting with a formula trigger are flagged by an optional rule (`formula_injection`) as a
  WARNING `Issue`.
- **Export (primary defense):** when writing CSV/TSV/XLSX, the export engine **neutralizes dangerous
  leading characters** by default — prefixing with a single quote (`'`) or escaping per a
  configurable policy (`export/sanitize_formulas`, default on). For XLSX, cells are written as
  explicit text type (not formula) so `=` is literal. The user can disable sanitization only with an
  explicit, warned opt-out.
- See [../03-engine/10-export-engine.md](../03-engine/10-export-engine.md) for the exact policy.

### 5.2 XLSX/XLS macros and external links
- `.xlsm`/macro-enabled content: Import Doctor reads only cell values via `openpyxl` (read-only) /
  `xlrd`; **macros (VBA) are never executed** and are not extracted. Macro-enabled workbooks are
  read as data only.
- **External links / DDE / `WEBSERVICE`/`HYPERLINK`** in source cells are read as their cached/text
  value, never resolved (no network — §2). On export, formulas are not propagated (values only,
  with formula sanitization).
- ZIP-bomb / oversized-shared-strings in XLSX (an XLSX is a zip): the reader enforces limits on
  decompressed size and shared-string count, raising `ParseError` on suspicious expansion rather
  than exhausting memory.

### 5.3 XML external entities (XXE) and entity expansion
`lxml` must be configured to **disable external entities and DTD loading**, or a crafted XML can
read local files (`file://`), reach internal network resources (SSRF), or blow up via entity
expansion ("billion laughs").

Mitigation — every XML parse uses a hardened parser:
```python
# infrastructure/parsers/xml_parser.py (illustrative)
parser = etree.XMLParser(
    resolve_entities=False,   # do NOT expand &entity; — blocks XXE / billion laughs
    no_network=True,          # never fetch external resources
    load_dtd=False,           # do not load external DTDs
    dtd_validation=False,
    huge_tree=False,          # cap tree/depth to resist expansion attacks
)
for _, elem in etree.iterparse(source, parser=parser, events=("end",), tag=record_tag):
    ...
    elem.clear()              # free memory (streaming, see large-file doc §8)
```
- `resolve_entities=False` is the key XXE defense.
- `no_network=True` enforces the offline guarantee at the parser level.
- Custom/nested entity definitions are rejected; depth and node-count limits guard expansion.

### 5.4 JSON
- Parsed with `ijson` (streaming) — no `eval`, no code execution. Deeply nested structures are
  bounded by a depth limit; oversized scalars are capped. Duplicate keys handled deterministically.

### 5.5 General
- **No `eval`/`exec`** of file content anywhere. No `pickle.load` of untrusted data. No dynamic
  import driven by file contents (plugin loading is separate and controlled — §6).
- Detected injection vectors surface as `Issue`s so the user is *informed*, not just silently
  protected.

| Vector | Format(s) | Default mitigation |
|---|---|---|
| Formula injection | CSV/TSV/XLSX | Export sanitization (on); import flag rule |
| Macro execution | XLSX/XLS/XLSM | Never executed; values only |
| External links / WEBSERVICE | XLSX/XLS | Not resolved (no network); values only |
| XXE / file read / SSRF | XML | `resolve_entities=False`, `no_network`, `load_dtd=False` |
| Billion laughs / zip bomb | XML / XLSX | `huge_tree=False`, depth/size/expansion limits |
| Oversized/nested payload | JSON/XML | Streaming + depth/size caps |

---

## 6. Plugin permission model and sandboxing

Third-party plugins are discovered via `importlib.metadata` entry points (see
[../04-plugins/01-plugin-architecture.md](../04-plugins/01-plugin-architecture.md)). They run
**in-process** (Python has no strong in-process sandbox), so the model is **declare-and-consent +
isolation + capability gating**, with honest limitations documented.

**Manifest-declared permissions** (`plugin.toml`):
```toml
[plugin]
id = "acme.vat_rules"
api_version = "1.x"
[permissions]
filesystem = "none"      # none | read-temp | read-user | read-write (path-scoped)
network    = false       # default false; honored only if plugins/allow_network is also true
```

**Enforcement and isolation:**
1. **Consent.** On first load of a plugin requesting elevated permissions (filesystem/network), the
   user is prompted; grants are stored in `plugins/permissions` (config doc §5). Default-deny.
2. **Network gate.** Even a plugin that *requests* network gets it only if BOTH its manifest
   declares it AND the global `plugins/allow_network` master switch is on. Default: blocked, so the
   offline guarantee holds regardless of plugin manifests. The audit-hook guard (§2) backs this.
3. **Capability injection.** Plugins receive only the ports/SDK surfaces they need (constructor
   injection), not the whole app. They do not get the raw `ConfigStore`, the source path, or the
   network client unless permitted.
4. **Failure isolation.** Discovery/load/init/run failures are caught and converted to `PluginError`
   (see [07-error-handling-and-logging.md](07-error-handling-and-logging.md)); one bad plugin is
   disabled and never crashes the app (see
   [../04-plugins/03-plugin-lifecycle-and-security.md](../04-plugins/03-plugin-lifecycle-and-security.md)).
5. **API-version compatibility** check prevents incompatible plugins from loading.
6. **Resource awareness.** Plugin rules run within the same cancellation/timeout regime; a runaway
   rule can be cancelled.

**Honest limitation:** in-process Python plugins are *not* a hard security boundary — a determined
malicious plugin running with the user's privileges can do what the user can. Therefore the docs
state plainly: **install only trusted plugins.** True sandboxing (subprocess isolation / OS sandbox
profiles / WASM) is a documented Future direction (§11). Signed plugins and a curated registry are
also future considerations.

---

## 7. License-file integrity

Offline, asymmetric-signature licensing (see
[../08-delivery/03-licensing.md](../08-delivery/03-licensing.md)):

- The license is a **signed file/key** (e.g. payload + Ed25519/RSA signature). The app embeds the
  vendor **public key**; validation is purely local — **no phone-home**.
- Validation checks: signature validity (public-key verify), payload integrity, tier, and expiry
  (for trials/time-limited). Tampering invalidates the signature → `LicenseError` → graceful
  downgrade to Free/trial, not a crash.
- Clock-rollback resistance for trials: store a monotonic "high-water" timestamp in config/data; a
  detected rollback flags suspicious state (best-effort, not DRM theater).
- Only the **path** to the license file and a cached tier are kept in config (config doc §5); the
  key itself is re-verified at startup.
- **Anti-tamper, realistically:** signature verification prevents forged licenses; we do not claim
  to stop a fully reverse-engineered binary. The goal is integrity and honesty, not unbreakable DRM.

---

## 8. Update-check security

The single optional network feature (see [../08-delivery/02-auto-update.md](../08-delivery/02-auto-update.md)):

- **User-controllable / disablable** (`update/check_enabled`; config doc §5). Off = fully offline.
- Fetches a **signed static JSON manifest** over **HTTPS** from a CDN; the manifest signature is
  verified with an embedded public key before any action.
- The downloaded update artifact's signature/hash is verified before it is applied on next launch;
  a bad signature aborts the update.
- The update check sends **no user data** — only a version request; no identifiers beyond what HTTP
  inherently exposes. No telemetry piggybacks on it.
- It runs in the isolated `UpdateChecker` module; the audit-hook guard (§2) whitelists only this
  path.

---

## 9. Local log and crash-report privacy

(See [07-error-handling-and-logging.md](07-error-handling-and-logging.md) §7–9 for detail.)

- Logs and crash reports are **local only**; nothing is transmitted automatically. No "send report"
  network button exists.
- **Sanitization is mandatory:** raw cell values are never logged; context is key-whitelisted;
  license keys are never logged; absolute paths/home directories are redacted by default
  (`privacy/redact_paths`, default on), keeping filenames but stripping directories.
- Crash reports exclude file contents; they include versions, traceback, sanitized context, and a
  log tail. The user explicitly chooses if/when to share a report (manual save + e-mail).
- Logs/crash reports/temp files use restrictive file permissions (user-only).
- A "Clear logs / recovery data" action lets the user purge local artifacts.

---

## 10. Security checklist

| Control | Status / mechanism |
|---|---|
| No network in core | Architecture + import-lint + audit hook + no wired adapters |
| No telemetry | No network log handlers (tested) |
| Source never mutated | Read-only source; staging overlay; export to separate file |
| Atomic writes | temp + fsync + os.replace everywhere |
| CSV formula injection | Export sanitization (default on) + import flag rule |
| Macros not executed | Values-only reads; VBA ignored |
| XXE / SSRF | lxml `resolve_entities=False`, `no_network`, `load_dtd=False` |
| Expansion/zip bombs | `huge_tree=False`, size/depth/decompression caps |
| No eval/exec/pickle of input | Enforced; code review + tests |
| Plugin default-deny perms | Manifest + consent + network master gate |
| Plugin failure isolation | Caught → PluginError; app survives |
| License integrity | Asymmetric signature, local verify |
| Update integrity | HTTPS + signed manifest + signed artifact verify |
| Log/crash privacy | Sanitized, local-only, redacted paths, restrictive perms |
| Temp/spill privacy | User-only perms; deleted on close |

---

## 11. Open questions / Future

- **Subprocess/WASM plugin sandbox** for a true security boundary; signed plugins + curated
  registry.
- **At-rest encryption** of session/recovery/spill artifacts for sensitive (payroll/HR)
  deployments, with OS keychain integration.
- **Hardened release build** enabling the `addaudithook` network kill-switch by default.
- **Tamper-evident audit log** of applied fixes for compliance use cases.
- **PII detection rules** to proactively warn before export to less-controlled formats.
- **Reproducible builds + published signatures** so users can verify the binary independently.
