# Documentation Generator

**Document:** 07-quality/06-documentation-generator.md
**Status:** Draft v1.0 (thin-spec, implemented Module 39)
**Last updated:** 2026-08-03
**Related:** [../03-engine/01-rule-engine.md](../03-engine/01-rule-engine.md), [../03-engine/05-health-score.md](../03-engine/05-health-score.md), [../RECONCILIATIONS.md](../RECONCILIATIONS.md)

## Purpose

Deterministic Markdown generators (`application/reporting/doc_generator.py`) that turn domain data
into shareable documents: a **rule reference** from `RuleMetadata`, a **validation report** from a
`ValidationReport` + `HealthScore`, and a **system-info** block. Pure functions — given the data
they return Markdown text; the caller saves or displays it. Thin-spec module — recorded in
[`../RECONCILIATIONS.md`](../RECONCILIATIONS.md) (#16).

## Generators

- `rule_reference_markdown(rules)` — a table of every rule (sorted by id) with category, dimension,
  default severity, and description (pipes escaped for Markdown tables).
- `validation_report_markdown(report, health=None)` — overall health/band (when present), total
  issue count, per-severity counts, and a per-rule totals table.
- `system_info_markdown(info)` — a sorted key/value block; **values are injected by the caller**
  (no environment reads here) so output stays deterministic and testable.

## Determinism

Rules are sorted by id and issues grouped by stable keys, so the same inputs always produce
byte-identical Markdown (ADR-001) — reports are diffable and reproducible.

## Out of scope (future)

HTML/PDF rendering, templating/branding, and localized report text are deferred; the Markdown
functions are the content source those would format.
