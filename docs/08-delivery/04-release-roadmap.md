# Release Roadmap

**Document:** 08-delivery/04-release-roadmap.md
**Status:** Draft v1.0
**Last updated:** 2026-06-28
**Related:** [01-packaging-and-distribution.md](01-packaging-and-distribution.md), [02-auto-update.md](02-auto-update.md), [03-licensing.md](03-licensing.md), [../01-requirements/01-functional-requirements.md](../01-requirements/01-functional-requirements.md), [../04-plugins/02-plugin-sdk.md](../04-plugins/02-plugin-sdk.md), [../07-quality/02-performance-and-benchmarks.md](../07-quality/02-performance-and-benchmarks.md), [../09-adr/ADR-001-no-ai-in-core.md](../09-adr/ADR-001-no-ai-in-core.md)

## Purpose

This document defines the phased delivery plan for Import Doctor — what ships in **MVP**, **v1.1**,
**v1.2**, and **Future** — with milestones, per-phase exit criteria, sequencing/dependencies, and
risks. It is the planning counterpart to the requirements and architecture specs and governs how
the locked technical decisions are rolled out over time.

---

## Table of Contents

1. [Roadmap principles](#1-roadmap-principles)
2. [Phase summary](#2-phase-summary)
3. [Dependency / sequencing graph](#3-dependency--sequencing-graph)
4. [MVP (v1.0)](#4-mvp-v10)
5. [v1.1](#5-v11)
6. [v1.2](#6-v12)
7. [Future](#7-future)
8. [Cross-cutting tracks](#8-cross-cutting-tracks)
9. [Risks and mitigations](#9-risks-and-mitigations)
10. [Open questions](#10-open-questions)

---

## 1. Roadmap principles

| Principle | Effect on sequencing |
|-----------|----------------------|
| **Architecture-first, vertical slices** | The hexagonal skeleton ([ADR-002](../09-adr/ADR-002-hexagonal-architecture.md)) and one end-to-end slice (import→validate→fix→export) land in MVP so every later feature plugs into stable ports. |
| **Offline + deterministic core from day one** | No AI in core ([ADR-001](../09-adr/ADR-001-no-ai-in-core.md)); no telemetry/network in MVP. |
| **Windows-first** | Largest target-user base (accountants/HR) is on Windows; macOS/Linux follow in v1.2 once packaging matures ([01-packaging](01-packaging-and-distribution.md)). |
| **Don't expose the plugin SDK until ports are stable** | Public SDK ([ADR-003](../09-adr/ADR-003-plugin-entrypoints.md)) is a **v1.2** commitment because publishing it freezes the contract. |
| **Monetization after value** | Licensing tiers ([03-licensing](03-licensing.md)) land in v1.2 once Pro-grade features (v1.1) exist to justify them; trial framework can exist earlier behind the scenes. |
| **Each phase is shippable** | Every phase ends in a releasable, signed build with green exit criteria. |

---

## 2. Phase summary

| Phase | Theme | Headline scope | Platforms | Licensing |
|-------|-------|----------------|-----------|-----------|
| **MVP (v1.0)** | Core data-quality loop | CSV/XLSX import→validate→fix→export, engine, undo/redo, diff, dark mode | Windows | Free only (no gating yet) |
| **v1.1** | Depth & breadth | JSON/XML, fuzzy duplicate merge UI, health-score dashboard, schema editor, profiles | Windows | Free (tiers not yet enforced) |
| **v1.2** | Platform & commercialization | Public Plugin SDK, macOS + Linux, auto-update, licensing tiers (trial→perpetual) | Windows, macOS, Linux | Free / Pro / Enterprise enforced |
| **Future** | Ecosystem | Integrations, plugin marketplace, optional AI plugin (out-of-core) | + (e.g., Flatpak) | + add-ons |

---

## 3. Dependency / sequencing graph

```
                 ┌───────────────────────── MVP (v1.0) ─────────────────────────┐
                 │ hexagonal skeleton + DI composition root                       │
                 │ Dataset/Issue/Fix domain + ports                               │
                 │ CSV + XLSX parsers (streaming)   ── Export engine (CSV/XLSX)    │
                 │ Rule engine + core rules + Fixers │                            │
                 │ QThread TaskManager (ADR-005)     │ Undo/Redo, Diff, Dark mode │
                 └───────────────┬───────────────────────────────┬───────────────┘
                                 │                                 │
            ┌────────────────────▼─────── v1.1 ───────────────────▼────────────────┐
            │ JSON (ijson) + XML (lxml) parsers/exporters                            │
            │ Fuzzy duplicate detection + Merge UI                                   │
            │ Schema validation + Schema editor                                      │
            │ Health-score dashboard (full)         Profiles                         │
            └────────────────────┬──────────────────────────────────────────────────┘
                                 │  (ports proven stable across many features)
            ┌────────────────────▼─────── v1.2 ────────────────────────────────────┐
            │ Public Plugin SDK + manifest (ADR-003)                                 │
            │ macOS (.app/notarize) + Linux (AppImage) packaging                     │
            │ Auto-update (signed manifest)         Licensing tiers (trial→perpetual)│
            └────────────────────┬──────────────────────────────────────────────────┘
                                 │
            ┌────────────────────▼─────── Future ──────────────────────────────────┐
            │ Integrations (DB/cloud connectors as plugins)                          │
            │ Optional AI plugin (strictly out-of-core, ADR-001)   Plugin marketplace│
            └───────────────────────────────────────────────────────────────────────┘
```

Hard dependencies: SDK (v1.2) requires the ports exercised by many features (v1.1); licensing
(v1.2) requires Pro-grade features (v1.1); auto-update (v1.2) requires multi-platform packaging
(v1.2) and the signing pipeline.

---

## 4. MVP (v1.0)

**Goal:** a genuinely useful, polished, offline Windows app that imports a CSV/XLSX, finds data
problems, fixes them reversibly, and exports clean output.

### Scope

| Area | In MVP |
|------|--------|
| Architecture | Hexagonal layers + manual DI composition root (`main.py`); import-lint in CI |
| Domain | `Dataset` (Arrow-backed), `Issue`, `Fix`/`FixCommand`, `Severity`, `RuleResult`, `Session` |
| Formats (in) | **CSV/TSV** (streaming, charset + dialect detection) and **XLSX** (openpyxl read-only); **XLS** (xlrd) if low-cost |
| Formats (out) | **CSV/TSV**, **XLSX** export (streaming) |
| Engine | Rule engine + a solid built-in rule catalog (empties, whitespace, types, dates, numbers, encoding, basic format checks) + paired Fixers; exact duplicate detection |
| Fix workflow | Auto-fix, bulk-fix with affected-count confirmation, staging (Apply/Discard), preview |
| Undo/Redo | Command pattern, undo/redo stacks, Action History panel |
| Diff | Side-by-side before/after grid, changed-cell highlighting, synced scroll |
| Concurrency | QThread `TaskManager`, progress + batched issue streaming + cancellation ([ADR-005](../09-adr/ADR-005-threading-model.md)) |
| Large files | Chunked/streaming parse; row-window virtualization; bounded memory |
| UI/UX | Main window, data grid, issues panel, dark/light themes + system-follow, core keyboard shortcuts |
| Reliability | Crash recovery (autosave journal), session save/restore, rotating local logs, plain-language error dialogs |
| Packaging | Windows PyInstaller one-folder + Inno Setup installer + code signing ([01-packaging](01-packaging-and-distribution.md)) |
| Privacy | Zero network, zero telemetry |

### Out of scope for MVP

JSON/XML, fuzzy duplicates + merge UI, schema editor, full health dashboard, profiles, plugin
SDK, macOS/Linux, auto-update, licensing enforcement, command palette (may slip in).

### Milestones

| # | Milestone |
|---|-----------|
| M0 | Repo, CI, hexagonal skeleton, import-lint, DI composition root |
| M1 | CSV streaming parser → `Dataset`; data grid renders 1M rows virtualized |
| M2 | Rule engine + first 10 rules + Fixers; issues stream into UI in batches |
| M3 | Staging + Apply/Discard + Undo/Redo + Action History |
| M4 | Diff viewer; preview-before-commit; bulk-fix with confirmation |
| M5 | XLSX import + CSV/XLSX export; exact duplicate detection |
| M6 | Theming, shortcuts, crash recovery, session save/restore, error/logging polish |
| M7 | Windows packaging + signing + installer; perf hardening |

### Exit criteria

- End-to-end: open dirty CSV/XLSX → validate → fix (single+bulk) → export clean file, fully
  reversible, original never mutated.
- **Performance:** open + validate 1M rows / ~500MB without UI freeze; first issues < 2s; bounded
  memory ([../07-quality/02-performance-and-benchmarks.md](../07-quality/02-performance-and-benchmarks.md)).
- Crash recovery restores an interrupted session.
- Signed Windows installer; clean install/uninstall; no network traffic observed.
- Test gates green: domain/service coverage targets, golden-file regression per format, UI smoke,
  import-lint ([../07-quality/01-testing-strategy.md](../07-quality/01-testing-strategy.md)).

---

## 5. v1.1

**Goal:** turn the MVP into a deep data-quality platform — more formats, smarter dedup, schemas,
and quality insight.

### Scope

| Feature | Notes |
|---------|-------|
| **JSON import/export** | Streaming via `ijson`; JSON Lines support ([ADR-004](../09-adr/ADR-004-parsing-libraries.md)) |
| **XML import/export** | Streaming via `lxml.etree.iterparse`; element↔column mapping |
| **Fuzzy duplicate detection + Merge UI** | Normalized blocking + similarity (token/Levenshtein/Jaro-Winkler); duplicate groups with representative row + confidence; interactive merge |
| **Health-score dashboard** | Weighted dimensions (Completeness/Validity/Uniqueness/Consistency/Accuracy/Timeliness); 0–100 + per-dimension drill-down |
| **Schema validation + editor** | Define/import `Schema`; constraints (type/required/regex/range/enum/unique/format); save/load JSON; draft inference from sample |
| **Profiles** | Saveable rule/option sets; per-session selection; export profiles |
| **Command palette** | Ctrl+Shift+P (if not in MVP) |

### Milestones

| # | Milestone |
|---|-----------|
| M8 | JSON parser/exporter + tests + golden files |
| M9 | XML parser/exporter + mapping UI |
| M10 | Fuzzy dedup engine + duplicate-group model |
| M11 | Merge UI on top of dedup |
| M12 | Schema model + validator + Schema editor |
| M13 | Health-score engine + dashboard with drill-down |
| M14 | Profiles + export profiles + change-log export |

### Exit criteria

- All four locked formats (CSV/XLSX/XLS, JSON, XML) import **and** export with golden-file
  regression coverage.
- Fuzzy dedup produces grouped duplicates with confidence; merge is reversible (undo).
- Schema editor round-trips schemas; validation emits typed issues.
- Health dashboard reflects engine results and drills down to issues.
- Performance targets maintained on the new formats.

---

## 6. v1.2

**Goal:** become a cross-platform, extensible, commercial product.

### Scope

| Feature | Notes / dependency |
|---------|-------------------|
| **Public Plugin SDK** | Versioned SDK package: stable interfaces, base classes, `plugin.toml` manifest, `api_version` compat ([ADR-003](../09-adr/ADR-003-plugin-entrypoints.md), [../04-plugins/02-plugin-sdk.md](../04-plugins/02-plugin-sdk.md)). Entry-point groups: `importdoctor.rules/fixers/parsers/exporters/schemas`. Lifecycle + sandbox/permissions; offline guarantee preserved. |
| **macOS packaging** | `.app` + codesign + notarization + DMG ([01-packaging §8](01-packaging-and-distribution.md)) |
| **Linux packaging** | AppImage ([01-packaging §9](01-packaging-and-distribution.md)) |
| **Auto-update** | Signed static JSON manifest, verify, stage on next launch, rollback, channels ([02-auto-update](02-auto-update.md)) |
| **Licensing tiers** | Offline signed licenses; trial→perpetual; Free/Pro/Enterprise gating ([03-licensing](03-licensing.md)) |

### Milestones

| # | Milestone |
|---|-----------|
| M15 | Freeze + version the public ports; publish Plugin SDK + sample plugins |
| M16 | macOS build/sign/notarize pipeline + DMG |
| M17 | Linux AppImage pipeline |
| M18 | Auto-update: manifest signing, client check/download/verify/stage/rollback, channels |
| M19 | Licensing: verifier, activation UI, trial framework, feature gates wired to v1.1 features |
| M20 | Commercial GA: store/website, purchase + license delivery, docs |

### Exit criteria

- Signed/notarized builds on all three platforms install cleanly and pass smoke tests.
- A third-party developer can build, package, install, and run a plugin using only the published
  SDK + docs; a bad plugin cannot crash the app.
- Auto-update upgrades a prior version end-to-end (verify→stage→apply→rollback path tested);
  fully disablable; offline guarantee intact.
- Trial→perpetual flow works offline; tier gating correct; no phone-home observed.

---

## 7. Future

| Theme | Examples |
|-------|----------|
| **Integrations** | Database/cloud connectors (read/write) implemented **as plugins** through existing ports — never compromising offline-by-default (each declares network permission). |
| **Plugin marketplace** | Discovery/distribution of third-party plugins; paid-plugin licensing interplay ([03-licensing §16](03-licensing.md)). |
| **Optional AI plugin** | Strictly out-of-core, opt-in, never gates the deterministic core path ([ADR-001](../09-adr/ADR-001-no-ai-in-core.md)). E.g., AI-assisted fix suggestions surfaced as advisory `Issue`s a user can accept. May run locally or call a user-configured endpoint — clearly disclosed, off by default. |
| **More distribution** | Flatpak ([01-packaging §9.2](01-packaging-and-distribution.md)), arm64 Linux, possibly constrained store editions. |
| **Collaboration / shared profiles & schemas** | Team libraries of schemas/profiles/rules. |
| **Scheduled / headless batch mode** | CLI to run a saved profile against files unattended. |

---

## 8. Cross-cutting tracks

These run continuously across all phases:

| Track | Per-phase obligation |
|-------|----------------------|
| **Testing** | pytest + pytest-qt; golden-file regression per format; per-rule tests; import-lint; coverage gates ([../07-quality/01-testing-strategy.md](../07-quality/01-testing-strategy.md)) |
| **Performance** | Benchmarks in CI; 1M-row target held every phase ([../07-quality/02-performance-and-benchmarks.md](../07-quality/02-performance-and-benchmarks.md)) |
| **CI/CD & signing** | Reproducible builds; signing pipeline matures from Windows (MVP) to all platforms (v1.2) ([../07-quality/03-ci-cd.md](../07-quality/03-ci-cd.md)) |
| **Accessibility** | Keyboard operability, screen-reader labels, high-contrast every phase ([../05-ui-ux/05-accessibility.md](../05-ui-ux/05-accessibility.md)) |
| **Docs** | This 52-doc spec suite kept current; user docs from MVP |
| **Security/privacy** | Offline + no-telemetry invariant audited every release ([../02-architecture/11-security-and-privacy.md](../02-architecture/11-security-and-privacy.md)) |

---

## 9. Risks and mitigations

| Risk | Phase | Impact | Mitigation |
|------|-------|--------|-----------|
| Performance target (1M rows) hard to hit in Python | MVP | High | Arrow-backed `Dataset`, streaming, virtualization, benchmarks gating CI; profile early |
| PyInstaller + pyarrow/lxml bundling pain | MVP/v1.2 | High | Dedicated packaging milestones; hidden-import hooks; size budget gate ([01-packaging §6](01-packaging-and-distribution.md)) |
| Premature SDK freeze locks bad contracts | v1.2 | High | Defer public SDK to v1.2 after ports proven across v1.1 features; version `api_version` |
| Code-signing / notarization friction (SmartScreen/Gatekeeper) | v1.2 | Med | EV cert + notarization pipeline; FP submissions ([01-packaging §7.4, §8.3](01-packaging-and-distribution.md)) |
| Auto-update bricking installs | v1.2 | High | Stage-on-launch + rollback + crash-loop sentinel ([02-auto-update §8–9](02-auto-update.md)) |
| Licensing too strict → harms paying users / too loose → revenue loss | v1.2 | Med | Honor-based offline model with grace; signed licenses; realistic anti-tamper ([03-licensing](03-licensing.md)) |
| Scope creep (AI pressure into core) | all | Med | ADR-001 locks deterministic core; AI only as future out-of-core plugin |
| Fuzzy dedup accuracy/perf | v1.1 | Med | Blocking + tunable thresholds; benchmark on realistic data |
| Cross-platform UI inconsistencies (PySide6) | v1.2 | Med | Design tokens/QSS; per-OS smoke tests |
| Single-maintainer bandwidth | all | Med | Phased shippable releases; cross-cutting CI automation |

---

## 10. Open questions

- Exact trial length and Free-tier caps (row caps, JSON/XML limits) — finalize before v1.2
  licensing ([03-licensing §7](03-licensing.md)).
- Whether XLS (legacy) ships in MVP or slips to v1.1.
- Whether the command palette is MVP or v1.1.
- macOS distribution as **universal2** single DMG vs two arch-specific DMGs ([01-packaging §8.2](01-packaging-and-distribution.md)).
- Delta updates vs full-artifact replace timing ([02-auto-update §16](02-auto-update.md)).
- Marketplace and paid-plugin model details (Future).
