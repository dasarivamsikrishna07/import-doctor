# Plugin Lifecycle and Security

**Document:** 04-plugins/03-plugin-lifecycle-and-security.md
**Status:** Draft v1.0
**Last updated:** 2026-06-28
**Related:** [01-plugin-architecture.md](01-plugin-architecture.md), [02-plugin-sdk.md](02-plugin-sdk.md), [04-example-plugins.md](04-example-plugins.md), [../02-architecture/07-error-handling-and-logging.md](../02-architecture/07-error-handling-and-logging.md), [../02-architecture/10-configuration.md](../02-architecture/10-configuration.md), [../02-architecture/11-security-and-privacy.md](../02-architecture/11-security-and-privacy.md), [../08-delivery/02-auto-update.md](../08-delivery/02-auto-update.md)

## Purpose

This document specifies the full plugin lifecycle — **discover → validate manifest → check compatibility → load → init → register → run → shutdown** — with the failure-isolation behavior at every step, and the security model: declared filesystem/network permissions, enforcement of the offline guarantee (network blocked by default), realistic mitigations for untrusted in-process code, enable/disable and trust prompts, versioning/upgrade/removal, and error containment + logging. It builds on [01-plugin-architecture.md](01-plugin-architecture.md) (extension points, isolation overview) and [02-plugin-sdk.md](02-plugin-sdk.md) (`plugin.toml`, permissions block).

---

## Table of contents

1. [Lifecycle overview](#1-lifecycle-overview)
2. [Stage-by-stage with failure isolation](#2-stage-by-stage-with-failure-isolation)
3. [State machine](#3-state-machine)
4. [Security model](#4-security-model)
5. [Permission model: filesystem & network](#5-permission-model-filesystem--network)
6. [Enforcing the offline guarantee](#6-enforcing-the-offline-guarantee)
7. [Untrusted-code risks and realistic mitigations](#7-untrusted-code-risks-and-realistic-mitigations)
8. [Trust prompts, enable/disable](#8-trust-prompts-enabledisable)
9. [Versioning, upgrade, removal](#9-versioning-upgrade-removal)
10. [Error containment and logging](#10-error-containment-and-logging)
11. [Open questions / Future](#11-open-questions--future)

---

## 1. Lifecycle overview

```
 discover ─► validate ─► check ─► load ─► init ─► register ─► run ─► shutdown
            manifest    compat                                (per
                                                              session)
   each arrow is a guarded transition; failure at any stage
   isolates THIS plugin and never aborts the others or the host
```

The lifecycle is owned by the **PluginManager** (application layer). Built-in components skip `discover`/`validate`/`check` (they are trusted and version-matched) but share `register`/`run`/`shutdown`. The guiding invariant from [01 §7](01-plugin-architecture.md): **a failure anywhere downgrades a feature, never the application.**

---

## 2. Stage-by-stage with failure isolation

| Stage | What happens | Failure mode | Isolation behavior |
| --- | --- | --- | --- |
| **1. Discover** | Enumerate `importlib.metadata.entry_points` for the five `importdoctor.*` groups; locate each distribution's `plugin.toml`. | Entry point points at a missing/renamed object; no `plugin.toml`. | Mark plugin `ERROR(discovery)`; log; continue with others. |
| **2. Validate manifest** | Parse `plugin.toml`; check required fields, id format, types, and that declared `[entrypoints]` match the real entry points. | Malformed TOML; missing `id`/`version`/`api_version`/`permissions`; entrypoint mismatch. | Mark `INVALID`; show reason in Plugin Manager; do not load. |
| **3. Check compat** | Compare manifest `api_version` to host `API_VERSION` (MAJOR.MINOR, see [01 §6](01-plugin-architecture.md)). | MAJOR mismatch; plugin MINOR > host MINOR. | Mark `INCOMPATIBLE` with actionable text ("needs Import Doctor ≥ X" / "needs plugin built for vY"); do not load. |
| **4. Load** | Import the entry-point module(s); resolve the class/provider objects. Done inside the isolation guard. | ImportError; syntax error; top-level exception; heavy import failure. | Catch, log `PluginError`, mark `FAILED(load)`; other plugins unaffected. |
| **5. Init** | Instantiate where needed; call `configure`/one-time setup; construct factories; build the permission-gated `Capabilities` from declared permissions. | Constructor throws; invalid declared permission; requests undeclared capability. | Catch → `FAILED(init)`; quarantine; never registered. |
| **6. Register** | Call `RuleRegistry.add_*` for each contribution with `CompMeta`. | Duplicate `comp_id` (collision with built-in or another plugin). | Reject the colliding contribution (built-in wins); log; the plugin's *other* contributions may still register. |
| **7. Run** | Engine constructs fresh component instances per run and invokes them (`evaluate`/`build`/`parse`/`export`) inside the per-invocation guard, passing a context with `cancel` + `capabilities`. | Component throws; infinite loop / hang; resource overuse; permission violation. | Per-call `guarded()` (see [01 §7](01-plugin-architecture.md)) turns exceptions into logged, surfaced errors; repeated failures → **quarantine** for the session; permission violation → blocked + quarantined. |
| **8. Shutdown** | On session close / app exit, call optional `shutdown` hooks; release capability handles; flush plugin-scoped logs. | `shutdown` throws; handle already closed. | Catch and log; proceed with remaining shutdowns; never block app exit. |

Each transition is wrapped:

```python
# application/plugins/lifecycle.py  (illustrative)
def advance(plugin: PluginRecord, stage: Stage, op: "Callable[[], None]") -> None:
    res = guarded(plugin.id, stage.name, op)     # from isolation harness
    if res.is_err:
        plugin.mark(Status.FAILED, stage=stage, error=res.error)
        quarantine.record(plugin.id, stage.name, res.error)
    else:
        plugin.mark(Status.advanced(stage))
```

---

## 3. State machine

```
                 ┌────────────┐  invalid manifest   ┌──────────┐
   DISCOVERED ──►│  VALIDATED │────────────────────►│ INVALID  │
                 └─────┬──────┘                      └──────────┘
                       │ ok                       incompatible
                       ▼                                │
                 ┌────────────┐  major/minor fail  ┌────▼─────────┐
                 │ COMPATIBLE │───────────────────►│ INCOMPATIBLE │
                 └─────┬──────┘                     └──────────────┘
            disabled │  │ enabled+trusted
                     ▼  ▼
              ┌─────────┐   load/init error   ┌────────┐
              │ LOADED  │────────────────────►│ FAILED │
              └────┬────┘                      └────────┘
                   │ registered
                   ▼
              ┌──────────┐  runtime errors > N   ┌────────────┐
              │  ACTIVE  │──────────────────────►│ QUARANTINED│
              └────┬─────┘                        └────────────┘
                   │ user disables / app exit
                   ▼
              ┌──────────┐
              │ DISABLED │  (persisted in config; not loaded next launch)
              └──────────┘
```

States are persisted where it matters: `DISABLED` and trust decisions live in the `ConfigStore` (see [../02-architecture/10-configuration.md](../02-architecture/10-configuration.md)); `QUARANTINED` is per-session (re-evaluated next launch). The Plugin Manager UI renders the current state and the reason string for any non-`ACTIVE` plugin.

---

## 4. Security model

The threat model assumes a plugin is **arbitrary third-party code** the user installed. The product guarantees that matter:

1. **Privacy / offline:** no user data leaves the machine. Network is denied by default and the host enforces this even against plugins (see [§6](#6-enforcing-the-offline-guarantee)).
2. **Data safety:** the original source file is never mutated; fixes apply to staging (see [../03-engine/06-fix-engine.md](../03-engine/06-fix-engine.md)). A malicious or buggy fixer cannot corrupt the user's input file.
3. **Availability:** a plugin cannot crash or hang the whole app (fault isolation + cancellation + quarantine).
4. **Informed consent:** anything beyond pure compute (filesystem beyond the chosen file, network) requires an explicit declared permission and a trust prompt.

What the model deliberately does **not** claim: it is **not** a hard security sandbox against a determined adversary running in-process Python (see the honest discussion in [§7](#7-untrusted-code-risks-and-realistic-mitigations) and [../02-architecture/11-security-and-privacy.md](../02-architecture/11-security-and-privacy.md)).

---

## 5. Permission model: filesystem & network

Permissions are **declared** in `plugin.toml` `[permissions]` (schema in [02 §7.3](02-plugin-sdk.md)) and **enforced** through the per-invocation `Capabilities` object the host injects. A plugin has no other sanctioned route to I/O — it depends on the SDK, not on `infrastructure/` adapters.

```python
# importdoctor.sdk — what a plugin may use (illustrative)
class Capabilities(Protocol):
    def open_selected(self, mode: "Literal['r','rb','w','wb']") -> "IO": ...  # only user-picked file(s)
    def open_path(self, path: str, mode: str) -> "IO": ...   # only if fs scope grants it; else PermissionError
    # NOTE: there is intentionally NO network method unless network=true is granted,
    #       in which case a guarded http client is provided.
```

| Declared | Capability handed to plugin | Default |
| --- | --- | --- |
| `filesystem = "none"` | No file handles. Pure compute. | ✅ default |
| `filesystem = "selected"` | `open_selected` only — the file(s) the user explicitly chose (parser source / exporter dest). | — |
| `filesystem = "read:<scope>"` / `"write:<scope>"` | `open_path` limited to the declared scope; requires trust prompt. | — |
| `network = false` | No network capability object exists for the plugin. | ✅ default |
| `network = true` | A guarded HTTP client, **only if** the host is not offline-locked and the user grants the trust prompt. | — |

Enforcement points:

- The `Capabilities` instance is constructed at **init** from the validated manifest. A plugin that declared `filesystem="none"` simply never receives file-opening methods that work.
- Any attempt to use a capability beyond what was declared/granted raises `PermissionError`, which the per-call guard turns into a logged `PluginError` and a quarantine record.
- Permissions are least-privilege: a parser that only needs the chosen file should declare `selected`, not a broad scope.

---

## 6. Enforcing the offline guarantee

The offline/no-telemetry guarantee is a **product promise** (brief: "No telemetry / no network by default"). Plugins are the main risk surface, so enforcement is layered and defense-in-depth:

1. **Default deny by manifest.** `network=false` is the default; the plugin receives no network capability object at all.
2. **No ambient network API.** The SDK exposes no networking helpers. A plugin can only reach the network via (a) the granted capability client, or (b) importing stdlib/third-party networking directly — which (1) and (3) address.
3. **Offline-locked mode.** A user/enterprise setting (`security.offline_locked = true`, default for Enterprise deployments) makes the host **refuse to grant `network=true` to any plugin**, regardless of declaration or prompt. Such plugins load with their network features disabled or are marked `INCOMPATIBLE(offline-locked)` if network is essential.
4. **Best-effort runtime guard.** When offline-locked, the host installs a process-level guard that intercepts outbound socket creation outside the sanctioned update channel and raises, logging the offending plugin. This is an availability/transparency control, **not** an unbreakable jail (see [§7](#7-untrusted-code-risks-and-realistic-mitigations)).
5. **Audit log.** Any granted network use is recorded in the local log with plugin id, host, and purpose. Logs stay local (no telemetry).

The **only** sanctioned outbound network call in the whole product is the optional, user-controllable auto-update check (see [../08-delivery/02-auto-update.md](../08-delivery/02-auto-update.md)); it is host code, not a plugin, and is exempt from the plugin guard.

```
 plugin wants network ──► network=true declared? ──no──► blocked (no client exists)
                               │ yes
                               ▼
                       offline_locked? ──yes──► refused (Enterprise policy)
                               │ no
                               ▼
                     user trust prompt granted? ──no──► blocked
                               │ yes
                               ▼
                       guarded HTTP client (audited, local-logged)
```

---

## 7. Untrusted-code risks and realistic mitigations

Plugins run **in-process** in the same Python interpreter. This document is deliberately honest: arbitrary in-process Python can, in principle, reach around any pure-Python guard (e.g., via `ctypes`, direct `socket`, monkeypatching). We therefore separate what is *guaranteed* from what is *best-effort*.

| Risk | Realistic mitigation | Guarantee level |
| --- | --- | --- |
| Plugin throws / crashes | Per-call `guarded()` + lifecycle guards; quarantine after N failures. | **Guaranteed** (host stays up). |
| Plugin hangs / infinite loop | Cooperative `CancelToken` checked between chunks/yields; user-cancellable tasks on worker threads (see [../02-architecture/05-concurrency-and-threading.md](../02-architecture/05-concurrency-and-threading.md)); watchdog can cancel a long-running task. | **Best-effort** (a plugin that ignores the token and spins in C cannot be force-killed in-process). |
| Plugin corrupts user data | Source file never mutated; fixes go to staging with explicit Apply/Discard and undo. | **Guaranteed.** |
| Plugin exfiltrates data over network | Default-deny + no SDK net API + offline-locked refusal + socket guard + audit log. | **Strong but best-effort** against a determined adversary in-process. |
| Plugin reads unrelated files | `Capabilities` least-privilege; `selected`/scoped fs; undeclared access raises. | **Best-effort** (a malicious plugin can still call `open()` directly). |
| Plugin id/component collision (squatting) | Built-ins win; namespaced ids required; collisions rejected + logged. | **Guaranteed.** |
| Supply-chain (malicious package) | Trust prompt on first enable; manifest shown; (future) signed/verified publishers. | **Mitigated**, primarily via informed consent. |

Honest stance and guidance:

- The model is **fault isolation + informed consent + defense-in-depth**, not a hardened sandbox. This is documented to users.
- For untrusted plugins, the realistic strong control is **don't enable them** and the enterprise **offline-locked + allowlist** policy.
- The credible path to a hard guarantee — **out-of-process plugins** with OS sandboxing/IPC — is recognized as Future work ([01 §10](01-plugin-architecture.md)); it is out of scope for MVP and the docs say so rather than overclaiming.

---

## 8. Trust prompts, enable/disable

### 8.1 First-enable trust prompt

A newly discovered third-party plugin defaults to **disabled** (or "discovered, not trusted"). Before it loads, the user sees a trust prompt summarizing the manifest:

```
┌─ Enable plugin? ───────────────────────────────────────────┐
│ ACME IBAN Validator   v1.3.0      by ACME Data Tools        │
│ id: com.acme.iban     api_version: 1.2                      │
│                                                            │
│ Validates and normalizes IBAN numbers (ISO 13616).         │
│                                                            │
│ Requested permissions:                                     │
│   • Network:    NONE                                       │
│   • Filesystem: NONE                                       │
│                                                            │
│ Contributes: 1 rule, 1 fixer, 1 schema pack                │
│                                                            │
│        [ Don't enable ]        [ Enable plugin ]           │
└────────────────────────────────────────────────────────────┘
```

- The prompt lists declared permissions verbatim; anything beyond pure compute is highlighted.
- Granting trust records the decision (plugin id + version + permission set) in `ConfigStore`. If a later version requests *more* permissions, trust is re-prompted (see [§9](#9-versioning-upgrade-removal)).
- In `offline_locked` mode, a `network=true` plugin shows that network will be refused.

### 8.2 Enable/disable lifecycle

- Enabled/disabled state is persisted (`plugins.enabled` in config). Disabled plugins are discovered but not loaded.
- The Plugin Manager screen lists every plugin with: name, id, version, api_version, source (builtin/plugin), status, declared permissions, contributed components, and toggle.
- Disabling at runtime removes its components from active use for new runs (registry honors `set_enabled`); MVP does not hot-unload mid-run.
- Built-ins can be disabled per **profile** (rule set) but are always trusted and present.

---

## 9. Versioning, upgrade, removal

| Operation | Behavior |
| --- | --- |
| **Install** | Add the distribution to the Import Doctor environment (Plugin Manager "Install…" or pip into the bundled env). Discovered next scan/launch; starts disabled until trusted. |
| **Upgrade** | New `version` detected. Re-check `api_version` compat. If the new version requests **more** permissions than previously granted, **re-prompt** trust; otherwise carry the existing trust forward. Quarantine state is cleared on upgrade. |
| **Downgrade** | Treated like an upgrade for compat/trust purposes (re-checked). |
| **Disable** | Persisted; not loaded next launch. Config and trust retained. |
| **Remove/uninstall** | Distribution removed from the environment. The host prunes its config entries (enabled/trust) on next launch and logs the removal. Sessions that referenced a now-missing plugin component load with that component shown as "unavailable (plugin removed)" — the rest of the session restores normally (see [../02-architecture/09-session-management.md](../02-architecture/09-session-management.md)). |
| **App update changes API_VERSION** | On host upgrade, all plugins are re-evaluated for compat; newly incompatible ones are marked and disabled with an explanatory reason. |

Trust records are keyed by `(plugin_id, version, permission_set_hash)` so that a re-published version with escalated permissions cannot silently inherit prior consent.

---

## 10. Error containment and logging

All plugin-originated errors funnel through the standard error-handling and logging architecture (see [../02-architecture/07-error-handling-and-logging.md](../02-architecture/07-error-handling-and-logging.md)).

- **Typed exception:** plugin failures are wrapped as `PluginError(plugin_id, stage_or_op, cause)`. Caught at the service boundary; never surfaced as a raw stack trace.
- **User-facing:** plain-language, actionable dialog/notification (e.g., "The ACME IBAN plugin failed and was disabled for this session. Your data is unaffected."). Full detail goes to the log only.
- **Plugin-scoped logger:** each plugin gets a logger tagged with its id (`importdoctor.plugin.com.acme.iban`), written to the rotating local log file under the OS user-data/log dir. No telemetry; logs never leave the machine.
- **Quarantine telemetry (local):** repeated failures increment a per-session counter; on threshold the component is auto-disabled and the user notified once. The event is logged with id, op, and error.
- **Crash isolation evidence:** because every plugin call is guarded and fixes target staging, a plugin failure leaves the session and source file intact; crash recovery (see [../02-architecture/08-crash-recovery.md](../02-architecture/08-crash-recovery.md)) is unaffected.

```python
# service boundary (illustrative)
try:
    issues = run_rule_guarded(rule, dataset, ctx)
except PluginError as e:
    log.error("plugin %s: %s", e.plugin_id, e, exc_info=e.cause)
    notify_user_plain(f"The “{display_name(e.plugin_id)}” plugin had a problem and was "
                      f"skipped. Your data is safe.")
    quarantine.maybe_disable(e.plugin_id)
```

---

## 11. Open questions / Future

| Topic | Status |
| --- | --- |
| Out-of-process plugin host with OS sandbox + IPC (true isolation) | Future; the credible path to hard guarantees. |
| Hard wall-clock timeout / forced cancellation of runaway plugins | Future; needs out-of-process model to be reliable. |
| Signed plugins + verified-publisher trust tier; enterprise allowlist of plugin ids | Planned; pairs with offline-locked mode. |
| Fine-grained filesystem scopes with path globs in the trust UI | Drafting. |
| Per-plugin resource quotas (memory/CPU) | Future; depends on process isolation. |

See [04-example-plugins.md](04-example-plugins.md) for concrete plugins exercising these permission and lifecycle paths, including the out-of-core AI-assist plugin that keeps AI strictly outside the deterministic core.
