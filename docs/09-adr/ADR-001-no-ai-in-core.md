# ADR-001: No AI in the Core Engine

**Status:** Accepted
**Date:** 2026-06-28
**Related:** [ADR-002-hexagonal-architecture.md](ADR-002-hexagonal-architecture.md), [ADR-003-plugin-entrypoints.md](ADR-003-plugin-entrypoints.md), [../03-engine/01-rule-engine.md](../03-engine/01-rule-engine.md), [../03-engine/06-fix-engine.md](../03-engine/06-fix-engine.md), [../02-architecture/11-security-and-privacy.md](../02-architecture/11-security-and-privacy.md), [../08-delivery/04-release-roadmap.md](../08-delivery/04-release-roadmap.md)

## Context

Import Doctor is an offline-first data-quality platform for accountants, HR/payroll admins, data
analysts, and ERP consultants. These users work with sensitive financial and personal data and
need to **trust, explain, and reproduce** every change made to their files (audit, compliance,
"why did this cell change?").

There is strong market pressure to "add AI" to data tools. AI/LLM-based validation and fixing,
however, is:

- **Non-deterministic** — the same input can yield different issues/fixes across runs, model
  versions, temperatures, or providers.
- **Hard to explain/audit** — a probabilistic suggestion is not a clear rule with a stable
  `rule_id` and a plain-language reason.
- **A privacy/offline risk** — most capable models are network/cloud services; routing user
  data to them would break the product's core promise that **no data leaves the machine**.
- **Operationally heavy** — model downloads, GPU/CPU cost, version drift, and failure modes that
  would gate the primary workflow if embedded in the core path.

The core value proposition — deterministic, explainable, offline data repair — is fundamentally
at odds with putting AI on the critical path.

## Decision

**The validation and fix engine (the core) is fully deterministic and contains no AI/ML.**

1. The core engine — `Dataset`, `Rule`, `Fixer`, `Issue`, `Fix`/`FixCommand`, rule engine,
   duplicate detection, schema validation, health score, fix/undo/diff — produces, for the same
   input and configuration, **the same issues and the same fixes every time**. (See
   [../03-engine/01-rule-engine.md](../03-engine/01-rule-engine.md).)
2. Every detected problem is an `Issue` with a stable `rule_id`, a `severity`, a **plain-language
   message**, a location, and (where applicable) a deterministic `suggested_fix`. No
   probabilistic output is part of the core.
3. **No AI dependency may be imported by `domain/` or be on the core import→validate→fix→export
   path.** This is consistent with the dependency rule in
   [ADR-002](ADR-002-hexagonal-architecture.md) and is checked by the import-lint test in CI.
4. **If AI is ever added, it lives only as an optional, out-of-core plugin** loaded through the
   standard entry-point plugin mechanism ([ADR-003](ADR-003-plugin-entrypoints.md)). Such a
   plugin:
   - is **opt-in** and **off by default**;
   - **never gates** or replaces the deterministic core path;
   - surfaces its output as **advisory** suggestions (e.g., proposed `Issue`s/fixes the user
     explicitly accepts), which then flow through the same reversible `FixCommand` machinery;
   - must declare any network permission and respect the offline-by-default guarantee
     ([../02-architecture/11-security-and-privacy.md](../02-architecture/11-security-and-privacy.md));
   - is a **Future** roadmap item, not a committed deliverable
     ([../08-delivery/04-release-roadmap.md](../08-delivery/04-release-roadmap.md)).

## Consequences

**Positive**

- **Reproducibility & auditability:** identical results across runs/machines/versions — essential
  for finance/compliance and for golden-file regression testing
  ([../07-quality/01-testing-strategy.md](../07-quality/01-testing-strategy.md)).
- **Explainability:** every change traces to a named rule with a human-readable reason.
- **Offline & private by construction:** no model calls, no data egress; the offline guarantee is
  trivially upheld in the core.
- **Performance & footprint:** no model weights to bundle/download; smaller artifacts
  ([../08-delivery/01-packaging-and-distribution.md](../08-delivery/01-packaging-and-distribution.md));
  predictable CPU/memory for the 1M-row performance target.
- **Testability:** deterministic outputs make per-rule unit tests and golden files reliable.

**Negative / trade-offs**

- We forgo "smart"/fuzzy capabilities that genuinely benefit from ML (e.g., free-text
  categorization, complex entity resolution) in the core. Mitigation: rich deterministic rules,
  schema validation, and **algorithmic** fuzzy duplicate detection (token/Levenshtein/
  Jaro-Winkler with tunable thresholds) cover much of the need without ML
  ([../03-engine/03-duplicate-detection.md](../03-engine/03-duplicate-detection.md)).
- Marketing cannot claim "AI-powered" for the core. This is an intentional positioning choice:
  **trustworthy and deterministic** over **buzzword**.
- Future AI features carry extra design cost (plugin isolation, advisory UX) — accepted.

**Neutral**

- The plugin architecture already required for extensibility ([ADR-003](ADR-003-plugin-entrypoints.md))
  is exactly the seam through which optional AI can later arrive without touching the core.

## Alternatives considered

| Alternative | Why rejected |
|-------------|--------------|
| **AI/LLM in the core validation/fix path** | Breaks determinism, explainability, reproducible tests; risks offline/privacy guarantee; cloud models would exfiltrate sensitive data. |
| **Bundled local model (on-device LLM) in core** | Huge artifact size, heavy CPU/GPU needs conflicting with non-technical users' machines and the 1M-row perf target; still non-deterministic; still gates the core path. |
| **Optional cloud AI feature toggled on by default** | Contradicts offline-first; surprises users; privacy risk. Rejected in favor of opt-in, off-by-default, out-of-core only. |
| **Hybrid: AI generates rules, core stays deterministic** | Interesting, but rule generation can be a *future* out-of-core authoring aid (produces deterministic rules the user reviews) — it still must not be on the runtime core path. Deferred under the same plugin model. |

This ADR is a **locked decision** for the product and supersedes any later request to embed AI in
the deterministic core.
