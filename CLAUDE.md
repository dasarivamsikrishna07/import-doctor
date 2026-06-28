# CLAUDE.md — Import Doctor

**Import Doctor** is an offline-first, cross-platform desktop **Data Quality Platform** that imports, validates, and repairs CSV / Excel (XLSX/XLS) / JSON / XML files and exports clean output — **no data ever leaves the machine, and there is no AI in the core engine.**

> **Read the docs before coding.** The `/docs` suite is the single source of truth. Before writing code for a feature, read its spec doc. If code and spec disagree, the spec wins; if the spec is wrong, fix the spec first. Full rules: **[docs/20-claude-development-rules.md](docs/20-claude-development-rules.md)**. Doc map: **[docs/README.md](docs/README.md)**.

## Binding decisions

| Area | Decision |
|------|----------|
| Language | Python 3.12+, full type hints, `mypy --strict` |
| UI | PySide6 (Qt 6), Qt **Widgets** (not QML), Model/View via `QAbstractItemModel` |
| Architecture | Hexagonal (Ports & Adapters); dependencies point **inward** only |
| Layers | `ui/` → `application/` → `domain/`; `infrastructure/` implements `domain/` ports |
| Composition root | `main.py` only — manual constructor-injection DI, **no DI framework** |
| Concurrency | UI on main thread only; all heavy work on `QThread` workers via signals; `TaskManager` + cooperative cancellation |
| Engine | Deterministic, no AI (ADR-001); rules + fixers paired by `rule_id`; self-register via `@register` into `RuleRegistry` |
| Mutations | In-memory staging; reversible `FixCommand` (`apply`/`revert`); source file never mutated; atomic writes |
| Parsing | Streaming/chunked: CSV pandas+pyarrow+charset-normalizer, XLSX openpyxl (streaming), XLS xlrd, JSON ijson, XML lxml iterparse |
| Plugins | `importlib.metadata` entry points: `importdoctor.{rules,fixers,parsers,exporters,schemas}`; versioned SDK + `plugin.toml`; failures isolated; network blocked by default |
| Privacy | Fully offline; only optional signed update check may use network; no telemetry; local-only logs/crash reports |
| Canonical names | `Dataset`, `Issue`, `Fix`/`FixCommand`, `Severity`, `RuleRegistry`, `TaskManager`, `FixService`, ports in `domain/ports.py` — use exactly |

## Top hard rules

1. Read the relevant `docs/` spec before writing code; spec is authoritative; fix spec before code if wrong.
2. **Dependency rule:** dependencies point inward only — enforced by import-lint in CI.
3. **`domain/` imports NOTHING heavy** — no Qt, pandas, pyarrow, parser libs, file/network I/O. Use ports.
4. Wire concrete types **only in `main.py`** (composition root); constructor injection; no DI framework.
5. **No business logic in widgets** — widgets render and emit intent; services compute.
6. **Never block the UI thread**; do heavy work on `QThread` workers; never touch widgets from a worker thread.
7. Rules and fixers are paired by `rule_id`; self-register via `@register`.
8. Every mutation is a reversible `FixCommand` applied to staging (Apply/Discard); bulk ops need preview + affected-count confirm.
9. **Never mutate the user's source file**; all writes (export/autosave/session/config) are atomic (temp + rename).
10. **Fully offline** — no network except the optional, user-disablable signed update check.
11. **No AI in the core engine** (ADR-001); engine is **deterministic** (sort output; no set/dict-order, time, RNG, or locale dependence).
12. **Bounded memory** — stream/chunk large files; never load a whole large file unnecessarily; virtualize UI rows.
13. **No telemetry / no phone-home**; logs and crash reports are local only; license validation is local.
14. Quality gates must pass: `mypy --strict`, `ruff`, `black`, **import-lint**, plus tests. Typed exceptions caught at the service boundary; never swallow exceptions; no raw stack traces to users.
15. Every rule/fixer/parser/exporter ships with unit tests + golden fixtures; reversibility and determinism tested; spec-first → tests (TDD) → implementation; update docs when behavior changes; **Conventional Commits**.

**Extend via the plugin/registration system — do not modify the core** unless the task genuinely requires it (then update the ADR/spec first).

For the full rules, Definition of Done, per-PR review checklist, and the task → spec pointer table, see **[docs/20-claude-development-rules.md](docs/20-claude-development-rules.md)**.
