# Plugin Architecture

**Document:** 04-plugins/01-plugin-architecture.md
**Status:** Draft v1.0
**Last updated:** 2026-06-28
**Related:** [02-plugin-sdk.md](02-plugin-sdk.md), [03-plugin-lifecycle-and-security.md](03-plugin-lifecycle-and-security.md), [04-example-plugins.md](04-example-plugins.md), [../02-architecture/01-architecture-overview.md](../02-architecture/01-architecture-overview.md), [../02-architecture/04-dependency-injection.md](../02-architecture/04-dependency-injection.md), [../03-engine/01-rule-engine.md](../03-engine/01-rule-engine.md), [../09-adr/ADR-003-plugin-entrypoints.md](../09-adr/ADR-003-plugin-entrypoints.md)

## Purpose

This document specifies how Import Doctor is extended at runtime by plugins. It defines the five extension points (rules, fixers, parsers, exporters, schemas), how built-in components and third-party plugins are discovered and registered into the `RuleRegistry`, how `api_version` compatibility is checked, and how a faulty plugin is isolated so it cannot crash the application. It is written for both core engineers and plugin authors; the companion [Plugin SDK](02-plugin-sdk.md) covers the public API surface in detail.

---

## Table of contents

1. [Design goals and constraints](#1-design-goals-and-constraints)
2. [Extension points and entry-point groups](#2-extension-points-and-entry-point-groups)
3. [Discovery: built-in vs third-party](#3-discovery-built-in-vs-third-party)
4. [The RuleRegistry](#4-the-ruleregistry)
5. [Registration mechanics](#5-registration-mechanics)
6. [api_version compatibility](#6-api_version-compatibility)
7. [Isolation and failure containment](#7-isolation-and-failure-containment)
8. [Extending the DI graph at runtime](#8-extending-the-di-graph-at-runtime)
9. [End-to-end discovery sequence](#9-end-to-end-discovery-sequence)
10. [Open questions / Future](#10-open-questions--future)

---

## 1. Design goals and constraints

The plugin system inherits the platform-wide constraints from the architecture brief and exists to make every interesting axis of Import Doctor extensible **without** recompiling or modifying the core.

| Goal | Implication |
| --- | --- |
| Same extension model for built-in and third-party | Built-ins and plugins both produce objects that satisfy the same `domain/ports.py` ports. The engine cannot tell them apart at execution time. |
| No AI in core (ADR-001) | The deterministic engine never depends on a plugin to function. AI, if present, is an *optional out-of-core* plugin (see [04-example-plugins.md §f](04-example-plugins.md)). |
| Offline guarantee | Plugins declare permissions; network is **blocked by default**. See [03-plugin-lifecycle-and-security.md](03-plugin-lifecycle-and-security.md). |
| Domain purity | `domain/` imports nothing heavy. Plugins depend on the **SDK** (a thin published façade over the ports), never on `infrastructure/` internals. |
| Crash isolation | One malformed or throwing plugin degrades gracefully; the host stays alive. |
| Stable contract | Plugins target a versioned `api_version`; the host refuses incompatible plugins rather than crashing on them. |

Non-goals for MVP: hot-reloading a plugin while a session is open; running plugins in separate OS processes (the isolation model is in-process — see [§7](#7-isolation-and-failure-containment) and the security doc for the rationale and limits).

---

## 2. Extension points and entry-point groups

Import Doctor exposes exactly **five** extension points. Each maps to a `domain` port and to one `importlib.metadata` entry-point group.

| Extension point | Port (`domain/ports.py`) | Entry-point group | What it contributes |
| --- | --- | --- | --- |
| Rule | `Rule` | `importdoctor.rules` | A detector that scans a `Dataset` and emits `Issue`s. |
| Fixer | `Fixer` | `importdoctor.fixers` | A repairer paired to a rule by `rule_id`; produces reversible `FixCommand`s. |
| Parser | `Parser` | `importdoctor.parsers` | Reads a file format and streams rows into a `Dataset`. |
| Exporter | `Exporter` | `importdoctor.exporters` | Writes a `Dataset` to an output format. |
| Schema pack | `SchemaValidator` / `Schema` provider | `importdoctor.schemas` | Ships predefined `Schema` definitions (column types, constraints) for a domain. |

These group names are **LOCKED** (see ADR-003). They are the contract between the host and every distributed plugin and must never be renamed.

```
                         Import Doctor host
   ┌───────────────────────────────────────────────────────────┐
   │  RuleRegistry                                               │
   │  ┌─────────┐ ┌─────────┐ ┌─────────┐ ┌──────────┐ ┌──────┐ │
   │  │ rules   │ │ fixers  │ │ parsers │ │ exporters│ │schema│ │
   │  └────▲────┘ └────▲────┘ └────▲────┘ └────▲─────┘ └──▲───┘ │
   └───────┼───────────┼───────────┼───────────┼──────────┼─────┘
           │           │           │           │          │
   importdoctor.rules  .fixers   .parsers   .exporters  .schemas   (entry-point groups)
           │           │           │           │          │
   ┌───────┴───────────┴───────────┴───────────┴──────────┴─────┐
   │  Built-ins (@register at import)   +   Third-party plugins  │
   │                                        (pip-installed pkgs) │
   └────────────────────────────────────────────────────────────┘
```

A single distributable plugin package MAY contribute to several groups at once (e.g., a rule **and** its paired fixer **and** a schema pack). The pairing of a rule with its fixer is by shared `rule_id`, not by package boundary.

---

## 3. Discovery: built-in vs third-party

Both kinds of components end up in the same `RuleRegistry`, but they are *discovered* by two different mechanisms.

### 3.1 Built-in components — `@register` at import time

Built-in rules/fixers/parsers/exporters/schemas live under `infrastructure/` and register themselves with a decorator at module import time. The composition root imports the built-in registration modules during startup; the side effect of import is registration.

```python
# infrastructure/rules/email_rule.py  (illustrative)
from importdoctor.sdk import BaseRule, register, Issue, Severity, Dataset

@register.rule(rule_id="builtin.email.format", api_version="1.0")
class EmailFormatRule(BaseRule):
    def evaluate(self, dataset: Dataset, ctx: "RuleContext") -> "Iterable[Issue]":
        ...
```

`@register.rule` / `.fixer` / `.parser` / `.exporter` / `.schema` push into a module-global **pending registry**, which the composition root drains into the real `RuleRegistry` instance it owns (no global singleton in the registry itself — see [§8](#8-extending-the-di-graph-at-runtime)).

> Built-ins are trusted code shipped inside the application bundle. They are **not** subject to the permission prompts or `api_version` rejection that apply to third-party plugins (their `api_version` always matches the host they ship with). They still go through the same `RuleRegistry.add(...)` API for uniformity.

### 3.2 Third-party plugins — `importlib.metadata` entry points

Installed Python distributions advertise their contributions in `pyproject.toml`:

```toml
# A third-party plugin's pyproject.toml
[project.entry-points."importdoctor.rules"]
iban_format = "id_iban.rule:IbanFormatRule"

[project.entry-points."importdoctor.fixers"]
iban_format = "id_iban.fixer:IbanFixer"

[project.entry-points."importdoctor.schemas"]
shopify_products = "id_shopify.schema:ShopifyProductsPack"
```

At startup the **PluginManager** enumerates entry points for the five groups via `importlib.metadata.entry_points(group=...)`, then drives each candidate through the full lifecycle (discover → validate manifest → check compat → load → init → register) described in [03-plugin-lifecycle-and-security.md](03-plugin-lifecycle-and-security.md).

```python
# application/plugins/discovery.py  (illustrative signature)
def discover_entrypoints() -> "list[EntryPointRef]":
    groups = ("importdoctor.rules", "importdoctor.fixers",
              "importdoctor.parsers", "importdoctor.exporters",
              "importdoctor.schemas")
    refs: list[EntryPointRef] = []
    for group in groups:
        for ep in importlib.metadata.entry_points(group=group):
            refs.append(EntryPointRef(group=group, name=ep.name, ep=ep))
    return refs
```

### 3.3 Comparison

| Aspect | Built-in (`@register`) | Third-party (entry points) |
| --- | --- | --- |
| Discovery trigger | Module import at startup | `importlib.metadata.entry_points` scan |
| Trust level | Trusted (in bundle) | Untrusted until user-approved |
| Manifest (`plugin.toml`) | Not required | **Required** (id, version, api_version, permissions) |
| `api_version` check | Implicit (same build) | **Enforced**, may reject |
| Permission model | N/A (full host trust) | Declared + enforced; network off by default |
| Enable/disable | Via profile/config | Via config + trust prompt |
| Failure isolation | Same isolation harness | Same isolation harness |

---

## 4. The RuleRegistry

`RuleRegistry` is the in-memory index of everything the engine can use. It is a `domain/ports.py` port (so the engine depends only on the interface) with a concrete implementation in `infrastructure/`. Despite the historical name "RuleRegistry," it indexes **all five** extension points.

```python
# domain/ports.py  (illustrative)
class RuleRegistry(Protocol):
    # registration (called by composition root / PluginManager only)
    def add_rule(self, rule_id: str, factory: "Factory[Rule]", meta: "CompMeta") -> None: ...
    def add_fixer(self, rule_id: str, factory: "Factory[Fixer]", meta: "CompMeta") -> None: ...
    def add_parser(self, parser_id: str, factory: "Factory[Parser]", meta: "CompMeta") -> None: ...
    def add_exporter(self, exporter_id: str, factory: "Factory[Exporter]", meta: "CompMeta") -> None: ...
    def add_schema(self, schema_id: str, provider: "SchemaProvider", meta: "CompMeta") -> None: ...

    # lookup (called by services / engine)
    def rules(self, *, enabled_only: bool = True) -> "Sequence[RegisteredRule]": ...
    def fixer_for(self, rule_id: str) -> "Fixer | None": ...
    def parser_for(self, format_hint: "FormatHint") -> "Parser | None": ...
    def exporter_for(self, fmt: str) -> "Exporter | None": ...
    def schema(self, schema_id: str) -> "Schema | None": ...

    # administration
    def set_enabled(self, comp_id: str, enabled: bool) -> None: ...
    def describe(self, comp_id: str) -> "CompMeta": ...
```

`CompMeta` carries provenance for diagnostics and the UI:

```python
@dataclass(frozen=True)
class CompMeta:
    comp_id: str                 # rule_id / parser_id / ...
    source: "Literal['builtin','plugin']"
    plugin_id: str | None        # plugin.toml id, if third-party
    plugin_version: str | None
    api_version: str             # contract the component targets
    enabled: bool
    permissions: "PermissionSet" # declared (plugins only)
```

Design rules:

- **Factories, not instances.** The registry stores factories so each engine run can construct fresh, stateless component instances (important for threaded execution — see [../02-architecture/05-concurrency-and-threading.md](../02-architecture/05-concurrency-and-threading.md)).
- **Collision policy:** `rule_id`/`parser_id`/etc. must be globally unique. On collision, built-ins win and the conflicting plugin component is rejected with a logged `PluginError` (the rest of that plugin may still load). Plugin authors are required to namespace ids (e.g., `acme.iban.format`).
- **Immutable after wiring (MVP):** the registry is populated during composition-root startup and the plugin scan, then treated as read-only for the session except for `set_enabled`.

---

## 5. Registration mechanics

The two discovery paths converge on the same registry calls.

```
@register decorator                 entry-point load
        │                                  │
        ▼                                  ▼
  PendingRegistrations          PluginManager.load(ep)
        │                                  │
        │  drain                           │ build CompMeta + factory
        ▼                                  ▼
        └──────────►  RuleRegistry.add_* (comp_id, factory, meta)  ◄────────┘
```

The decorator does **not** touch a global singleton registry; it appends a descriptor to a process-local pending list keyed by group. The composition root owns the single authoritative `RuleRegistry` and explicitly drains the pending list into it. This keeps the registry injectable and testable (a test can build its own registry with only fake components).

```python
# application/plugins/registration.py  (illustrative)
def register_builtins(registry: RuleRegistry) -> None:
    import importdoctor.builtins  # noqa: F401  -> triggers @register side effects
    for desc in drain_pending():
        registry.add(desc.group, desc.comp_id, desc.factory, desc.meta)

def register_plugin(registry: RuleRegistry, loaded: "LoadedPlugin") -> None:
    for contrib in loaded.contributions:        # one per entry point
        registry.add(contrib.group, contrib.comp_id, contrib.factory, contrib.meta)
```

Each `add` is wrapped so an exception (e.g., a duplicate id, a factory that fails to import) is caught, logged, surfaced in the Plugin Manager UI, and **does not** abort the remaining registrations.

---

## 6. api_version compatibility

The SDK publishes a single `api_version` (the contract version of the ports + base classes). It uses **semantic versioning at the MAJOR.MINOR level** for compatibility decisions (PATCH is ignored for compat). See [02-plugin-sdk.md §SemVer](02-plugin-sdk.md) for what changes bump which component.

Each plugin declares the `api_version` it was built against in `plugin.toml`. The host compares it to the SDK version it ships.

```python
# application/plugins/compat.py  (illustrative)
def is_compatible(plugin_api: "Version", host_api: "Version") -> "Compat":
    if plugin_api.major != host_api.major:
        return Compat.INCOMPATIBLE            # hard reject
    if plugin_api.minor > host_api.minor:
        return Compat.NEEDS_NEWER_HOST        # reject, prompt user to update app
    return Compat.OK                          # same major, plugin minor <= host minor
```

| Case | Rule | Host behavior |
| --- | --- | --- |
| MAJOR mismatch | Breaking contract change | Reject; mark plugin "Incompatible (needs vX)"; do not load. |
| Plugin MINOR > host MINOR | Plugin uses newer additive features | Reject; suggest updating Import Doctor. |
| Plugin MINOR ≤ host MINOR, same MAJOR | Backward compatible | Load normally. |
| PATCH differences | Bug fixes only | Ignored for compat. |

Rejection here is *graceful*: the plugin is listed in the Plugin Manager with its status and reason, never loaded, and never able to throw into the engine. This is the first isolation boundary (see [§7](#7-isolation-and-failure-containment)).

---

## 7. Isolation and failure containment

Plugins run **in-process** (Python objects in the host interpreter). True OS-level sandboxing of arbitrary in-process Python is not achievable in pure Python; the security document is explicit and honest about this (see [03-plugin-lifecycle-and-security.md §untrusted-code risks](03-plugin-lifecycle-and-security.md)). What the architecture *does* guarantee is **fault isolation**: a buggy or throwing plugin degrades a feature, not the app.

Isolation boundaries, in order:

1. **Compatibility gate** (§6) — incompatible plugins never load.
2. **Manifest validation** — a malformed `plugin.toml` aborts that plugin only.
3. **Sandboxed import/init** — loading an entry point and constructing the component happens inside a guarded call; an exception disables that plugin and logs a `PluginError`.
4. **Per-invocation guard** — every call into a plugin component (e.g., `Rule.evaluate`, `Fixer.build`) is wrapped by the engine so an exception becomes a logged, surfaced issue rather than a crash. A plugin that throws repeatedly is *quarantined* for the session.
5. **Resource/permission guard** — file/network access is mediated (see security doc); network is denied by default to preserve the offline guarantee.

```python
# application/plugins/isolation.py  (illustrative)
def guarded(plugin_id: str, op: str, fn: "Callable[[], T]") -> "Result[T]":
    try:
        return Ok(fn())
    except Exception as exc:                      # noqa: BLE001 - boundary
        log.error("plugin %s failed in %s", plugin_id, op, exc_info=exc)
        quarantine.record(plugin_id, op, exc)
        return Err(PluginError(plugin_id, op, exc))
```

Quarantine policy (MVP): after N failures in a session, the component is auto-disabled for the remainder of the session and the user is notified once. The original source file is never touched (fixes apply to staging only — see [../03-engine/06-fix-engine.md](../03-engine/06-fix-engine.md)), so a misbehaving fixer cannot corrupt user data.

```
 plugin call ──► guarded() ──► OK ──► result flows to engine
                    │
                    └─► EXC ──► log + quarantine ──► engine continues
                                                     (issue/feature skipped)
```

---

## 8. Extending the DI graph at runtime

Import Doctor uses **manual constructor injection** with a composition root in `main.py` and **no DI framework** (see [../02-architecture/04-dependency-injection.md](../02-architecture/04-dependency-injection.md)). Plugins extend the object graph, but only at the registry seam — they never reach into the wiring.

How a plugin participates in DI:

- The composition root builds core singletons (config store, session store, logger, task manager, the `RuleRegistry`) first.
- It then runs built-in registration and the plugin scan, both of which only call `RuleRegistry.add_*`. Plugins thereby add *leaf* nodes (component factories) to the graph; they cannot inject into or replace core services.
- Plugin components receive a narrow, host-constructed **context object** at run time (not the whole container). This is the dependency-inversion seam for plugins:

```python
# domain/ports.py — what a Rule sees (illustrative)
@dataclass(frozen=True)
class RuleContext:
    params: "Mapping[str, object]"   # validated config for this rule
    logger: "Logger"                 # scoped, plugin-tagged logger
    cancel: "CancelToken"            # cooperative cancellation
    capabilities: "Capabilities"     # permission-gated fs/net handles (usually fs-only)
```

The host injects `RuleContext`/`ExportContext`/`ParseContext` per invocation. A plugin asks for I/O *through* `capabilities`, which enforces declared permissions; it cannot import `infrastructure/` adapters directly because it only depends on the SDK. This keeps the dependency rule intact: plugin → SDK (façade over `domain`), never plugin → core internals or core → plugin (core depends only on the `RuleRegistry` port).

```
 main.py (composition root)
   │ builds
   ▼
 core singletons ── inject ──► services ──► engine
   │ owns
   ▼
 RuleRegistry ◄── add_* ── built-ins (@register)
        ▲
        └──────── add_* ── PluginManager ◄── entry points
                                 │ injects per call
                                 ▼
                          RuleContext / ExportContext (permission-gated)
```

---

## 9. End-to-end discovery sequence

```mermaid
sequenceDiagram
    participant Main as main.py (composition root)
    participant Reg as RuleRegistry
    participant PM as PluginManager
    participant EP as importlib.metadata
    participant Plug as Third-party plugin

    Main->>Reg: create registry
    Main->>Reg: register_builtins()  (import side effects)
    Main->>PM: scan(config.enabled_plugins)
    PM->>EP: entry_points(group="importdoctor.*")
    EP-->>PM: candidate entry points
    loop per candidate
        PM->>Plug: read plugin.toml (manifest)
        PM->>PM: validate manifest
        PM->>PM: check api_version compat
        alt compatible & enabled & trusted
            PM->>Plug: load() + init(ctx)
            PM->>Reg: add_* (factory, CompMeta)
        else rejected/disabled/untrusted
            PM->>PM: log reason; mark status; skip
        end
    end
    Main->>Reg: (read-only) used by engine & services
```

The full per-step failure handling for this sequence is specified in [03-plugin-lifecycle-and-security.md](03-plugin-lifecycle-and-security.md).

---

## 10. Open questions / Future

| Topic | Status |
| --- | --- |
| Out-of-process / subprocess isolation for untrusted plugins | Future. In-process for MVP; honest limits documented in security doc. |
| Hot reload of a plugin during an open session | Future. MVP wires once at startup. |
| Plugin-contributed UI panels (beyond rules/fixers/parsers/exporters/schemas) | Out of scope for the five-point model; would need a sixth, UI-aware extension point. |
| Dependency resolution between plugins (one plugin requiring another) | Discouraged; each plugin should be self-contained. Revisit if demand appears. |
| Signed plugins / registry of verified publishers | Future enhancement to the trust model (see security doc). |

See also: [02-plugin-sdk.md](02-plugin-sdk.md) for the author-facing API, and [04-example-plugins.md](04-example-plugins.md) for worked designs.
