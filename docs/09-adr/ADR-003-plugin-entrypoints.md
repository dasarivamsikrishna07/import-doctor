# ADR-003: Plugin Discovery via Entry Points + Versioned SDK + Manifest

**Status:** Accepted
**Date:** 2026-06-28
**Related:** [ADR-001-no-ai-in-core.md](ADR-001-no-ai-in-core.md), [ADR-002-hexagonal-architecture.md](ADR-002-hexagonal-architecture.md), [ADR-004-parsing-libraries.md](ADR-004-parsing-libraries.md), [../04-plugins/01-plugin-architecture.md](../04-plugins/01-plugin-architecture.md), [../04-plugins/02-plugin-sdk.md](../04-plugins/02-plugin-sdk.md), [../04-plugins/03-plugin-lifecycle-and-security.md](../04-plugins/03-plugin-lifecycle-and-security.md), [../08-delivery/01-packaging-and-distribution.md](../08-delivery/01-packaging-and-distribution.md), [../08-delivery/03-licensing.md](../08-delivery/03-licensing.md)

## Context

Import Doctor must be extensible: third parties (and we ourselves) need to add **rules**,
**fixers**, **parsers**, **exporters**, and **schemas** without modifying or recompiling the core.
The extension seam already exists architecturally — the domain ports
([ADR-002](ADR-002-hexagonal-architecture.md)). What remains is to choose a **discovery,
packaging, versioning, and isolation mechanism** that:

- works in a **PyInstaller-frozen** application (no usable `pip` at runtime —
  [../08-delivery/01-packaging-and-distribution.md](../08-delivery/01-packaging-and-distribution.md));
- gives third parties a **stable, versioned contract** they can build against;
- preserves the **offline-by-default** and **deterministic core** guarantees
  ([ADR-001](ADR-001-no-ai-in-core.md));
- **isolates failures** so one bad plugin cannot crash the app;
- supports both **first-party (bundled)** and **user-installed third-party** plugins.

Python's standard extension mechanism is `importlib.metadata` **entry points**, which integrates
with normal packaging and avoids ad-hoc plugin scanners.

## Decision

**Use `importlib.metadata.entry_points` for discovery, a versioned Plugin SDK for the contract,
and a `plugin.toml` manifest for metadata/compatibility/permissions.**

### 1. Entry-point groups

Plugins advertise extensions under these groups:

| Group | Provides | Port implemented |
|-------|----------|------------------|
| `importdoctor.rules` | Validation rules | `Rule` |
| `importdoctor.fixers` | Repairers paired by `rule_id` | `Fixer` |
| `importdoctor.parsers` | Format readers | `Parser` |
| `importdoctor.exporters` | Format writers | `Exporter` |
| `importdoctor.schemas` | Schema providers | `SchemaValidator`/`Schema` |

- **Built-in** rules/fixers/parsers/exporters self-register via a `@register` decorator into the
  `RuleRegistry` at import time; they are also exposed as first-party entry points so the same
  discovery path works in the freeze (with `copy_metadata` in the PyInstaller spec).
- **Third-party** plugins are discovered by scanning these groups, including a writable
  **user plugins directory** under the user data dir
  ([../08-delivery/01-packaging-and-distribution.md §10](../08-delivery/01-packaging-and-distribution.md))
  that is added to discovery — so users drop in a self-contained plugin folder rather than
  `pip install`-ing into a frozen interpreter.

### 2. Versioned Plugin SDK

A separately versioned **`importdoctor-sdk`** package exposes:

- the **stable public interfaces** (the domain ports re-exported as the public contract),
- **base classes** (`BaseRule`, `BaseFixer`, `BaseParser`, `BaseExporter`) with conveniences,
- the public domain types a plugin needs (`Issue`, `Fix`/`FixCommand`, `Severity`, `Dataset`
  protocol, `RuleContext`),
- an **`API_VERSION`** constant for compatibility checks.

Third parties depend only on `importdoctor-sdk`, never on app internals. SDK versioning follows
semver; the host advertises a supported `api_version` range. This is a **v1.2** public commitment
([../08-delivery/04-release-roadmap.md](../08-delivery/04-release-roadmap.md)) — deliberately
deferred until the ports are proven stable across many features, because publishing the SDK
freezes the contract.

### 3. `plugin.toml` manifest

Each plugin ships a manifest declaring identity, compatibility, entry points, and permissions:

```toml
# plugin.toml
[plugin]
id = "com.acme.iban-rules"
name = "IBAN & SWIFT Rules"
version = "1.0.0"
api_version = ">=1.0,<2.0"        # host SDK compatibility range
author = "Acme GmbH"

[entry_points]
"importdoctor.rules"   = ["acme_iban.rules:IbanRule", "acme_iban.rules:SwiftRule"]
"importdoctor.fixers"  = ["acme_iban.fixers:IbanFixer"]

[permissions]
filesystem = "none"               # none | read:<paths> | readwrite:<paths>
network    = "none"               # none | declared (must be explicitly justified & user-approved)
```

### 4. Lifecycle (per [../04-plugins/03-plugin-lifecycle-and-security.md](../04-plugins/03-plugin-lifecycle-and-security.md))

```
discover → validate manifest → check api_version compat → load → init → register → (run) → shutdown
```

- **Compatibility:** if `api_version` is incompatible with the host, the plugin is rejected with a
  clear message and **not** loaded.
- **Failure isolation:** discovery, load, init, and per-call execution are wrapped so a raising or
  crashing plugin is disabled and reported (typed `PluginError`), **never** taking down the app.
  A bad plugin's `Issue`s/fixes are simply absent; the deterministic core continues.
- **Permissions / sandboxing:** the offline guarantee is the default — the core **blocks network
  access** for plugins unless a plugin explicitly declares `network` and the user approves. File
  access is likewise declared. This keeps [ADR-001](ADR-001-no-ai-in-core.md) and privacy intact
  even with third-party code (any future AI plugin must declare its network permission).

### 5. Licensing interaction

Installing/running third-party plugins and authoring with the SDK are **Pro+** capabilities
([../08-delivery/03-licensing.md §7](../08-delivery/03-licensing.md)); licensing gates
*availability*, not engine behavior — a loaded plugin's rules still run deterministically through
the same engine.

## Consequences

**Positive**

- **Standard, well-understood mechanism:** entry points integrate with normal Python packaging and
  `importlib.metadata`; no bespoke plugin loader to maintain.
- **Stable third-party contract:** the versioned SDK + `api_version` lets plugins survive host
  upgrades and gives clear compatibility signaling.
- **Clean architectural fit:** plugins implement the very same domain ports used internally
  ([ADR-002](ADR-002-hexagonal-architecture.md)) — extension without core change.
- **Safety:** manifest-declared permissions + failure isolation preserve offline/deterministic
  guarantees even with untrusted code.
- **Works frozen:** with `copy_metadata` + a user plugins directory, discovery works inside a
  PyInstaller build without requiring runtime `pip`.

**Negative / trade-offs**

- **PyInstaller friction:** dynamic imports/entry points are invisible to PyInstaller's static
  analysis; first-party plugin modules must be listed as hidden imports and metadata copied
  ([../08-delivery/01-packaging-and-distribution.md §4–5](../08-delivery/01-packaging-and-distribution.md)).
- **Contract maintenance burden:** a public SDK must be versioned and kept backward-compatible;
  hence its deferral to v1.2 after the ports stabilize.
- **Sandboxing is best-effort:** Python in-process isolation is not a hard security boundary;
  permissions are declarative + enforced where feasible (network blocking), and users are warned
  that plugins are third-party code. Strong OS-level sandboxing is a Future consideration.
- **Distribution complexity:** users install plugins as self-contained folders (not pip), which
  needs clear UX and a managed user plugins directory.

**Neutral**

- The same entry-point seam is the designated home for any **future optional AI plugin**
  ([ADR-001](ADR-001-no-ai-in-core.md)) and for **integration connectors**
  ([../08-delivery/04-release-roadmap.md](../08-delivery/04-release-roadmap.md)).

## Alternatives considered

| Alternative | Why rejected |
|-------------|--------------|
| **Ad-hoc folder scan / `importlib` over a plugins dir only** | Reinvents entry points; weaker metadata/versioning; we still use a user-dir scan but layered on the entry-point model, not instead of it. |
| **Custom plugin registry config file listing module paths** | Brittle, manual, no standard packaging integration, easy to misconfigure. |
| **`pluggy` (pytest's plugin system) / hook-based** | Capable, but adds a dependency and a hook paradigm that overlaps with our port/registry model; entry points + ports are simpler and idiomatic for our needs. |
| **`pip install` plugins into the frozen app at runtime** | No usable pip/interpreter in a PyInstaller freeze; would break packaging and offline guarantees. |
| **No public SDK (plugins import app internals)** | Couples plugins to internals, breaks them on every refactor, no compatibility signaling. |
| **OS-process-isolated plugins (subprocess sandbox)** | Strong isolation but heavy IPC/serialization cost incompatible with per-cell/per-chunk rule execution and streaming; revisit only for high-risk plugin classes in the Future. |
