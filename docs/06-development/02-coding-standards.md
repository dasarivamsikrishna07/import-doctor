# Coding Standards

**Document:** 06-development/02-coding-standards.md
**Status:** Draft v1.0
**Last updated:** 2026-06-28
**Related:** [01-folder-structure.md](01-folder-structure.md), [03-data-models-and-interfaces.md](03-data-models-and-interfaces.md), [../02-architecture/01-architecture-overview.md](../02-architecture/01-architecture-overview.md), [../02-architecture/07-error-handling-and-logging.md](../02-architecture/07-error-handling-and-logging.md), [../02-architecture/11-security-and-privacy.md](../02-architecture/11-security-and-privacy.md), [../07-quality/01-testing-strategy.md](../07-quality/01-testing-strategy.md)

## Purpose

This document defines the enterprise coding standards every contribution to Import Doctor must satisfy. It is intentionally prescriptive: style, typing, naming, layering, error handling, logging, immutability, security, and Git workflow are all locked so that the codebase reads as if written by one careful author. Standards are mechanically enforced wherever possible (ruff, black, mypy `--strict`, import-linter, pre-commit, CI) so review can focus on design, not formatting.

## Table of Contents

1. [Toolchain & enforcement](#1-toolchain--enforcement)
2. [Python style](#2-python-style)
3. [Typing rules](#3-typing-rules)
4. [Naming conventions](#4-naming-conventions)
5. [Docstrings & comments](#5-docstrings--comments)
6. [Module & layer boundary rules](#6-module--layer-boundary-rules)
7. [Error handling](#7-error-handling)
8. [Logging](#8-logging)
9. [Immutability & dataclasses](#9-immutability--dataclasses)
10. [Concurrency rules](#10-concurrency-rules)
11. [Dependency management](#11-dependency-management)
12. [Git: branches, commits, PRs](#12-git-branches-commits-prs)
13. [Code review checklist](#13-code-review-checklist)
14. [Security coding rules](#14-security-coding-rules)
15. [Open questions / future](#15-open-questions--future)

---

## 1. Toolchain & enforcement

| Concern | Tool | Gate |
|---|---|---|
| Formatting | `black` (configured in `[tool.black]`, line length 100) | pre-commit + CI |
| Linting | `ruff` (E, F, I, UP, B, S, ANN, RUF, …) | pre-commit + CI |
| Import sorting | `ruff` (isort rules `I`) | pre-commit + CI |
| Type checking | `mypy --strict` | CI (blocking) |
| Layer boundaries | `import-linter` | CI (blocking) |
| Security lint | `ruff` `S` (bandit ruleset) + `pip-audit` | CI |
| Tests/coverage | `pytest` + `coverage` | CI (blocking) |

All gates run in `.pre-commit-config.yaml` locally and again in `.github/workflows/ci.yml`. A PR cannot merge with any gate red. See [../07-quality/03-ci-cd.md](../07-quality/03-ci-cd.md).

---

## 2. Python style

- **Target runtime:** Python 3.12+. Use modern syntax (PEP 604 unions `X | None`, PEP 585 builtins `list[str]`, `match` where it clarifies).
- **Formatter is authority:** `black` decides all whitespace, quotes (double), trailing commas. Never hand-format against the formatter. `ruff format` is not a substitute: it wraps assert messages and conditional expressions differently, so running both makes them undo each other.
- **Line length:** **100 characters.** Comments and docstrings wrap at 100 too.
- **Imports:** absolute imports only (no relative beyond a package's own `__init__` re-exports). Grouped stdlib / third-party / first-party, sorted by ruff. No wildcard imports. No conditional imports except documented optional-dependency shims in `infrastructure`.
- **f-strings** for interpolation; never `%` or `.format` in new code. No f-strings in `logging` calls (see §8).
- **No mutable default arguments.** Use `None` sentinels.
- **Comprehensions** preferred over `map`/`filter` + lambda; keep them single-purpose and readable.
- **Pathlib** (`pathlib.Path`) for all filesystem paths; never string concatenation of paths.
- **Encoding is explicit:** every `open()` passes `encoding=`. Default text encoding for our outputs is UTF-8.
- **No `print`** in library/app code — use the injected `Logger` port. `print` is allowed only in `scripts/`.
- **Function size:** prefer functions under ~40 lines and cyclomatic complexity under ruff's configured threshold; extract helpers rather than nest deeply.

---

## 3. Typing rules

- **`mypy --strict` everywhere.** No implicit `Any`; functions fully annotated (params + return). `disallow_untyped_defs`, `disallow_any_generics`, `warn_return_any`, `no_implicit_optional` all on.
- **Ports are `typing.Protocol`s**, defined in `domain/ports.py`. Adapters are structurally checked against them; we do **not** require nominal inheritance for ports (structural typing keeps `domain` dependency-free). Base convenience classes in the SDK may use ABCs.
- **`@runtime_checkable`** only where a runtime `isinstance` check on a Protocol is genuinely needed (e.g., plugin validation); prefer static checks otherwise.
- **No `Any`** unless unavoidable at an untyped third-party boundary; isolate it in one adapter function and immediately narrow to a typed value. Justify each `Any` with a comment.
- **`cast`** is a last resort and must carry a one-line rationale.
- **`# type: ignore[code]`** must be specific (with the error code) and commented; bare ignores are forbidden by ruff.
- **Type aliases** for domain vocabulary live in `domain/types.py` (`CellValue`, `RowIndex`, `ColumnId`, `ChunkSize`). Use them instead of raw primitives where they add meaning.
- **`Final`** for module-level constants; **`Literal`** for closed string/option sets; **`Enum`** for `Severity`, `QualityDimension`, etc.
- **Generics**: prefer `Sequence`/`Mapping`/`Iterable` (read) and `MutableSequence`/`MutableMapping` (write) over concrete containers in signatures.
- **Third-party stubs:** libraries without type info (`openpyxl`, `xlrd`, `ijson`) get per-module `ignore_missing_imports` overrides in `mypy.ini`, never a global relaxation. Adapter wrappers expose fully typed surfaces.
- The SDK ships `py.typed` (PEP 561) so plugin authors get our types.

---

## 4. Naming conventions

| Element | Convention | Example |
|---|---|---|
| Package / module | `lower_snake_case` | `validation_service.py` |
| Class / Protocol / Enum | `PascalCase` | `RuleEngine`, `Parser`, `Severity` |
| Function / method / variable | `lower_snake_case` | `apply_fix`, `n_rows` |
| Constant | `UPPER_SNAKE_CASE` | `DEFAULT_CHUNK_SIZE` |
| Type alias | `PascalCase` | `CellValue` |
| Private (internal) | leading underscore | `_plan_chunks` |
| Test module / function | `test_*` | `test_whitespace_fixer.py` |
| Qt signals | `lowerCamelCase` (Qt idiom) | `issuesBatch`, `finished` |

Additional rules:
- **`rule_id`** is a stable, namespaced, kebab-or-dot string (e.g., `core.validity.date-format`). It is the contract that pairs a `Rule` with its `Fixer`, names golden cases, and appears in `Issue`s — never rename a shipped `rule_id` (deprecate instead).
- Booleans read as predicates: `is_required`, `has_header`, `can_fix`.
- Avoid abbreviations except canonical ones (`id`, `df` only inside a parser adapter, `qss`). Use full words in domain code.
- Qt signal handlers: `on_<object>_<signal>` slots; Qt-mandated camelCase only for actual `Signal`/overrides.

---

## 5. Docstrings & comments

- **Style:** Google-style docstrings (`Args:`, `Returns:`, `Raises:`). One imperative summary line, blank line, then details.
- **Required** on: every public module, public class, public function/method, every port Protocol method, and every `rule_id` (document what it detects and what its fixer does).
- **Optional** on trivially self-evident private helpers, but a one-liner is encouraged.
- **Ports** document the contract precisely: pre/postconditions, exceptions raised, streaming/cancellation behavior, and determinism guarantees.
- **Comments explain "why," not "what."** No commented-out code in commits. `TODO(owner):` / `FIXME(owner):` must reference an issue.
- Public docstrings avoid stack-trace jargon; user-facing strings (`Issue.message`, dialog text) are plain language per the product guarantee.

```python
def apply(self) -> None:
    """Apply this fix to the staging layer.

    Mutates only the in-memory staging copy; the original source file is never
    touched. Calling ``revert`` restores the prior cell value exactly.

    Raises:
        FixError: If the target location no longer exists in the staging dataset.
    """
```

---

## 6. Module & layer boundary rules

The hexagonal dependency rule (see [01-folder-structure.md](01-folder-structure.md) and [../09-adr/ADR-002-hexagonal-architecture.md](../09-adr/ADR-002-hexagonal-architecture.md)) is **enforced**, not aspirational.

**Domain purity (LOCKED):** `domain/` may import only the standard library and `typing`. It must **not** import:
`PySide6`/`PyQt`, `pandas`, `pyarrow`, `openpyxl`, `xlrd`, `ijson`, `lxml`, `charset_normalizer`, or perform any file/network I/O.

**`application/`** may import `domain`; must **not** import `infrastructure`, `ui`, or Qt.

**`infrastructure/`** may import `domain` and third-party libs; must **not** import `application` or `ui`. (`config_store`/`session_store` may use `QtCore.QSettings` as a storage primitive — permitted because they are adapters, not `domain`.)

**`ui/`** may import `application` (services, DTOs) and `domain` (for typing); must **not** import `infrastructure`.

**`main.py`** is the only module permitted to import all layers (composition root).

`.importlinter` contracts (illustrative):

```ini
[importlinter]
root_packages = importdoctor

[importlinter:contract:layers]
name = Hexagonal layers
type = layers
layers =
    importdoctor.ui
    importdoctor.application
    importdoctor.domain
containers = importdoctor

[importlinter:contract:domain-purity]
name = Domain imports nothing heavy
type = forbidden
source_modules = importdoctor.domain
forbidden_modules =
    PySide6
    pandas
    pyarrow
    openpyxl
    xlrd
    ijson
    lxml
    charset_normalizer

[importlinter:contract:app-no-qt]
name = Application is Qt-free
type = forbidden
source_modules = importdoctor.application
forbidden_modules = PySide6
```

A failing contract fails CI (`tests/architecture/test_import_lint.py`). New cross-layer dependencies require an explicit contract change reviewed as an architectural decision.

---

## 7. Error handling

Follows [../02-architecture/07-error-handling-and-logging.md](../02-architecture/07-error-handling-and-logging.md).

- **Typed domain exceptions** only, defined in `domain/errors.py`: `ParseError`, `UnsupportedFormatError`, `ValidationError`, `SchemaError`, `FixError`, `PluginError`, plus a base `ImportDoctorError`. Adapters wrap library exceptions into these at the boundary (e.g., `lxml.XMLSyntaxError → ParseError`).
- **No bare `except:`** and no `except Exception` that swallows. Catch the narrowest type. If you must catch broadly (plugin isolation, top-level UI handler), log full detail and re-surface a typed error.
- **Errors are surfaced at the service boundary** and rendered to users as **plain-language, actionable dialogs** — never raw tracebacks. Full detail (type, message, stack, context) goes to the log.
- **Exception chaining**: always `raise NewError(...) from original` to preserve cause.
- **No control flow via exceptions** for expected, frequent conditions (e.g., a cell failing a rule is an `Issue`, not an exception).
- **Resource safety:** use `with` for all files/handles; ensure cancellation/cleanup paths release resources.
- **Cancellation** is cooperative via `CancellationToken`, checked between chunks; a cancelled task raises a dedicated `OperationCancelled` and is reported as a clean cancel, not an error.

---

## 8. Logging

Follows [../02-architecture/07-error-handling-and-logging.md](../02-architecture/07-error-handling-and-logging.md).

- Use the injected **`Logger` port**, backed by stdlib `logging` with a **rotating file handler** under the OS user-data/log dir. App/library code never configures handlers directly (only `main.py`/infrastructure does).
- **No telemetry, no network logging — ever.** Crash reports are written locally only. This is a product guarantee (see [../02-architecture/11-security-and-privacy.md](../02-architecture/11-security-and-privacy.md)).
- **Lazy formatting:** `logger.info("parsed %s rows", n)` — never `logger.info(f"...")` (avoids cost + keeps structure).
- **Levels:** `DEBUG` developer detail; `INFO` lifecycle/use-case milestones; `WARNING` recoverable anomalies; `ERROR` failed operations; `CRITICAL` app-threatening. User actions log at `INFO`.
- **Structured context** via `extra=` (session id, rule_id, file size class) — never log file *contents* or full paths containing personal data beyond what's needed; redact where required.
- One logger per module: `logger = logging.getLogger(__name__)`.

---

## 9. Immutability & dataclasses

- **Value objects are frozen.** `Issue`, `Severity` payloads, `RuleResult`, `Schema`, `HealthScore`, `Location`, `ParseOptions`, and DTOs are `@dataclass(frozen=True, slots=True)` (or `NamedTuple` for tiny tuples). They are hashable, comparable, and safe to pass across threads.
- **`FixCommand` is mutable-by-design** only in that it captures `old_value`/`new_value` and acts on staging; its identity/labels are immutable. Reversibility (`apply`/`revert`) is mandatory and unit-tested.
- **No shared mutable global state.** Configuration and registries are injected, not module-level singletons (the `RuleRegistry` is built in `main.py`).
- Prefer **pure functions** in `domain` (e.g., `scoring.py`) — same input, same output, no side effects (supports ADR-001 determinism).
- Use `@dataclass(frozen=True, slots=True)` for memory efficiency on large collections of value objects (millions of `Issue`s must stay bounded — see [../07-quality/02-performance-and-benchmarks.md](../07-quality/02-performance-and-benchmarks.md)).
- Defensive copying at boundaries when accepting mutable inputs that we retain.

---

## 10. Concurrency rules

Follows [../02-architecture/05-concurrency-and-threading.md](../02-architecture/05-concurrency-and-threading.md).

- **Qt touches the main thread only.** No widget/model access off the GUI thread.
- All parse/validate/fix/export work runs on a `Worker(QObject)` moved to a `QThread`; results return via signals (`progress`, `issuesBatch`, `finished`, `failed`).
- Cross-thread payloads must be **immutable value objects** (frozen dataclasses) or copies; never pass live mutable models.
- **No `time.sleep`/busy-waits** on the GUI thread. Long work is always off-thread.
- Cancellation is cooperative; check the token between chunks, not per-cell.
- Avoid shared mutable state between worker and UI; communicate by signals/queues.

---

## 11. Dependency management

- **Single source of truth:** declared deps in `pyproject.toml`; fully pinned + hashed in `uv.lock`. CI and packaging install from the lock for reproducibility.
- **Adding a dependency** requires: justification in the PR, a license check (compatible with commercial distribution), a size/footprint note (it ships in the installer), and confirmation it is imported **only** in `infrastructure` (never `domain`).
- Locked core libs (do not swap without an ADR): PySide6, pandas+pyarrow, openpyxl, xlrd, ijson, lxml, charset-normalizer (see [../09-adr/ADR-004-parsing-libraries.md](../09-adr/ADR-004-parsing-libraries.md)).
- **`pip-audit`** runs in CI; known-vulnerable versions block merge.
- The **SDK keeps a minimal dependency surface** (no Qt, no heavy parsers) so plugin authors aren't forced into our stack.

---

## 12. Git: branches, commits, PRs

**Branching (trunk-based):**
- `main` is always releasable and protected.
- Work on short-lived branches: `feat/<area>-<slug>`, `fix/<area>-<slug>`, `chore/…`, `docs/…`, `perf/…`, `refactor/…`.
- Release branches `release/x.y` cut for stabilization; tags `vX.Y.Z` trigger release automation.

**Commits — Conventional Commits:**
```
<type>(<scope>): <imperative summary, ≤72 chars>

<body: what & why, wrapped at 72>

<footer: BREAKING CHANGE:, Refs #123>
```
Types: `feat`, `fix`, `perf`, `refactor`, `docs`, `test`, `build`, `ci`, `chore`. Scope is an area (`parsers`, `rule-engine`, `ui`, `sdk`). Commit history feeds `CHANGELOG.md` and semantic versioning.

**Pull requests:**
- Small and focused; one logical change.
- Description states intent, approach, and test evidence; links the issue.
- All CI gates green; at least one approving review (two for changes to `domain`, ports, security, or the SDK public surface).
- No merge to `main` without passing import-lint, mypy, tests, and coverage gates.
- Squash-merge with a Conventional Commit title.

**Versioning:** Semantic Versioning for both the app and the SDK. The SDK's `__api_version__` follows semver independently; a breaking plugin-contract change is a major SDK bump (see [../04-plugins/02-plugin-sdk.md](../04-plugins/02-plugin-sdk.md)).

---

## 13. Code review checklist

Reviewers verify every item; authors self-check first.

**Architecture & boundaries**
- [ ] Code is in the correct layer; no inward-rule violation; import-lint passes.
- [ ] No Qt/pandas/heavy lib leaked into `domain`/`application`.
- [ ] New external behavior expressed via a port, with an adapter in `infrastructure`.

**Correctness & design**
- [ ] Logic is deterministic where required (no hidden randomness/time/locale dependence in domain) per [../09-adr/ADR-001-no-ai-in-core.md](../09-adr/ADR-001-no-ai-in-core.md).
- [ ] Fixers are reversible (`apply`/`revert` symmetric) and never mutate source files.
- [ ] Edge cases: empty file, single row, huge file, mixed encodings, malformed input.

**Typing & style**
- [ ] Fully typed; mypy `--strict` clean; no unjustified `Any`/`cast`/ignores.
- [ ] Names follow conventions; `rule_id`s stable; docstrings present on public surface.

**Concurrency**
- [ ] No Qt off the main thread; cross-thread data is immutable; cancellation honored.

**Errors & logging**
- [ ] Typed exceptions; chained with `from`; user-facing messages are plain language.
- [ ] No telemetry/network; no sensitive data or file contents logged.

**Security** (see §14)
- [ ] XML parsing hardened (XXE off); CSV export escapes formula triggers; paths validated.

**Tests**
- [ ] Unit tests for new domain logic; service tests with fakes; golden case if a format-visible behavior changed; coverage targets met (see [../07-quality/01-testing-strategy.md](../07-quality/01-testing-strategy.md)).

**Performance**
- [ ] Streaming preserved; no full-file load; no per-cell allocation hot spots; benchmarks unaffected or improved (see [../07-quality/02-performance-and-benchmarks.md](../07-quality/02-performance-and-benchmarks.md)).

---

## 14. Security coding rules

Aligned with [../02-architecture/11-security-and-privacy.md](../02-architecture/11-security-and-privacy.md). Import Doctor ingests untrusted files; treat all input as hostile.

**XML / XXE**
- Parse with `lxml` using a hardened parser: `resolve_entities=False`, `no_network=True`, `dtd_validation=False`, `load_dtd=False`, `huge_tree=False`. Disable external entity and DTD resolution to prevent XXE and billion-laughs/entity-expansion attacks. Stream via `iterparse` and clear processed elements to bound memory.

```python
parser = etree.XMLParser(
    resolve_entities=False, no_network=True,
    load_dtd=False, dtd_validation=False, huge_tree=False,
)
```

**CSV formula injection (CSV/TSV/XLSX export)**
- When exporting, any cell value beginning with `=`, `+`, `-`, `@`, tab, or carriage return must be neutralized (prefix with `'` or per the configured escape policy) so spreadsheet apps don't execute it. This applies to CSV, TSV, and values written into XLSX. Document the policy in the export options.

**Path handling**
- Use `pathlib.Path`; resolve and validate user-supplied paths. Reject path traversal (`..`) for any internal/derived path. Never construct shell commands from input. Atomic writes (temp file + `os.replace`) for autosave/exports so a crash can't corrupt a file (see [../02-architecture/08-crash-recovery.md](../02-architecture/08-crash-recovery.md)). Never overwrite the original source file.

**Archives / decompression**
- Guard against zip-bomb / decompression-bomb inputs (XLSX is a zip): bound expansion ratio and total size; stream rather than fully expand.

**Deserialization**
- Never `pickle`/`eval`/`exec` untrusted data. Sessions and schemas use JSON with a validated schema; reject unknown/dangerous fields.

**Plugins**
- Plugins are isolated; manifest declares filesystem/network permissions; **network is blocked by default** to preserve the offline guarantee. Validate `api_version` before loading; one bad plugin must not crash the app (see [../04-plugins/03-plugin-lifecycle-and-security.md](../04-plugins/03-plugin-lifecycle-and-security.md)).

**Network & licensing**
- The only optional outbound call is the signed auto-update check, user-disablable (see [../08-delivery/02-auto-update.md](../08-delivery/02-auto-update.md)). License files are validated locally via asymmetric signature — no phone-home (see [../08-delivery/03-licensing.md](../08-delivery/03-licensing.md)).

**Secrets**
- No secrets, keys, or tokens in source or logs. Signing keys live only in CI secrets/HSM (see [../07-quality/03-ci-cd.md](03-ci-cd.md)).

`ruff`'s `S` (bandit) ruleset enforces many of these statically; the security review (`/security-review`) covers the rest before release.

---

## 15. Open questions / future

- Whether to adopt `pydantic` for schema/session (de)serialization vs. hand-rolled dataclass JSON — leaning hand-rolled in `infrastructure` to keep `domain` dependency-free.
- Formalizing a complexity/maintainability budget (e.g., radon thresholds) in CI.
- Adding `mutmut`/mutation testing for the rule/fixer core once the suite stabilizes.
- A documented deprecation policy timeline for `rule_id`s and SDK contracts.
