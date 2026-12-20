# CI / CD Pipeline

**Document:** 07-quality/03-ci-cd.md
**Status:** Draft v1.0
**Last updated:** 2026-06-28
**Related:** [01-testing-strategy.md](01-testing-strategy.md), [02-performance-and-benchmarks.md](02-performance-and-benchmarks.md), [../06-development/01-folder-structure.md](../06-development/01-folder-structure.md), [../06-development/02-coding-standards.md](../06-development/02-coding-standards.md), [../08-delivery/01-packaging-and-distribution.md](../08-delivery/01-packaging-and-distribution.md), [../08-delivery/02-auto-update.md](../08-delivery/02-auto-update.md)

## Purpose

This document specifies Import Doctor's continuous-integration and continuous-delivery pipeline: the ordered quality stages, the cross-platform GitHub Actions build matrix, caching, signing/notarization, release automation that feeds packaging and auto-update, branch protections, and the versioning scheme. The pipeline turns the coding standards, testing strategy, and performance gates into automated, release-blocking checks, and produces signed, distributable artifacts for Windows, macOS, and Linux from a single tagged commit.

## Table of Contents

1. [Pipeline overview](#1-pipeline-overview)
2. [Triggers](#2-triggers)
3. [Stage 1 — Static gates](#3-stage-1--static-gates)
4. [Stage 2 — Unit tests](#4-stage-2--unit-tests)
5. [Stage 3 — Integration & adapters](#5-stage-3--integration--adapters)
6. [Stage 4 — UI tests](#6-stage-4--ui-tests)
7. [Stage 5 — Golden regression](#7-stage-5--golden-regression)
8. [Stage 6 — Performance gate](#8-stage-6--performance-gate)
9. [Stage 7 — Build matrix per OS](#9-stage-7--build-matrix-per-os)
10. [Stage 8 — Package, sign & notarize](#10-stage-8--package-sign--notarize)
11. [Stage 9 — Release & auto-update](#11-stage-9--release--auto-update)
12. [Caching strategy](#12-caching-strategy)
13. [Secrets & signing keys](#13-secrets--signing-keys)
14. [Branch protections](#14-branch-protections)
15. [Versioning scheme](#15-versioning-scheme)
16. [Open questions / future](#16-open-questions--future)

---

## 1. Pipeline overview

```text
 PR / push                                    tag vX.Y.Z
    │                                              │
    ▼                                              ▼
┌─────────────────────────────────────────┐   ┌──────────────────────────────────┐
│ ci.yml                                   │   │ release.yml                       │
│ 1 static  (lint·format·type·import-lint) │   │  (after ci.yml passes)            │
│ 2 unit    (domain + application)         │   │ 7 build matrix  Win/macOS/Linux   │
│ 3 integ   (infrastructure + plugins)     │   │ 8 package·sign·notarize           │
│ 4 ui      (pytest-qt, offscreen)         │   │ 9 publish artifacts + update      │
│ 5 golden  (per format regression)        │   │   manifest (signed)               │
│ 6 perf-lite (S-tier budgets)             │   └──────────────────────────────────┘
└─────────────────────────────────────────┘
        nightly: perf.yml (full M/L perf gate)
```

Stages 1–6 are **fail-fast and ordered**: a red earlier stage skips later ones (cheap checks first). Stages 7–9 run only on release tags after the full CI suite is green.

---

## 2. Triggers

| Workflow | Trigger | Purpose |
|---|---|---|
| `ci.yml` | `push` to any branch, `pull_request` to `main`/`release/*` | Full quality gate |
| `perf.yml` | nightly `schedule`, `pull_request` touching engine paths, release tags | Performance regression gate (M/L tier) |
| `release.yml` | `push` of tag `v*.*.*` (after `ci.yml` success) | Build, sign, publish, update manifest |

`pull_request` runs use the merge ref; required checks must pass before merge (see §14).

---

## 3. Stage 1 — Static gates

Single fast job (Linux, one Python). Blocking. Mirrors `.pre-commit-config.yaml` so local and CI agree.

- `ruff check` (lint, incl. security `S` ruleset) and `black --check` (formatting; `black` is the one formatter, not `ruff format`).
- `mypy --strict` across `src/` (app + SDK).
- **import-linter** contracts (`lint-imports`) — enforces hexagonal layers and **domain purity** (no Qt/pandas/heavy libs in `domain`). Also asserted in-suite by `tests/architecture/test_import_lint.py`.
- `pip-audit` for known-vulnerable dependencies.

```yaml
jobs:
  static:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: astral-sh/setup-uv@v5
      - run: uv sync --frozen --all-extras
      - run: uv run ruff check . && uv run black --check .
      - run: uv run mypy --strict src
      - run: uv run lint-imports        # import-linter contracts
      - run: uv run pip-audit
```

---

## 4. Stage 2 — Unit tests

Fast tier: pure `domain` + `application` (fake ports). Runs on the full OS matrix (Win/macOS/Linux) because determinism and path/encoding parity must hold everywhere (see [01-testing-strategy.md §9](01-testing-strategy.md)). Branch coverage collected; domain ≥ 95%, application ≥ 90% (per [01-testing-strategy.md §14](01-testing-strategy.md)). Coverage uploaded as an artifact and ratcheted on `main`.

```yaml
  unit:
    needs: static
    strategy:
      fail-fast: false
      matrix: { os: [ubuntu-latest, windows-latest, macos-latest] }
    runs-on: ${{ matrix.os }}
    steps:
      - uses: actions/checkout@v4
      - uses: astral-sh/setup-uv@v5
      - run: uv sync --frozen
      - run: uv run pytest tests/domain tests/application --cov --cov-branch
```

---

## 5. Stage 3 — Integration & adapters

`tests/infrastructure` + `tests/plugins` (real libraries, small fixtures): parsers/exporters, Arrow dataset, spill, autosave atomicity, config round-trip, plugin discovery/isolation/permissions. Runs on the OS matrix (binding/IO behavior differs per OS). Includes XXE-hardening and CSV formula-injection assertions.

---

## 6. Stage 4 — UI tests

`tests/ui` via **pytest-qt**, headless with `QT_QPA_PLATFORM=offscreen` (+ `xvfb` on Linux if needed). Smoke + interaction + worker signal/cancellation contracts (see [01-testing-strategy.md §6](01-testing-strategy.md)). Runs on the OS matrix to catch platform-specific Qt issues.

---

## 7. Stage 5 — Golden regression

`tests/golden` parametrized over CSV/XLSX/JSON/XML cases (dirty input → expected clean output). Runs on the OS matrix so line-ending/encoding/locale divergence is caught. Golden updates are reviewed PR changes, never auto-regenerated in CI (see [01-testing-strategy.md §7](01-testing-strategy.md)).

---

## 8. Stage 6 — Performance gate

In `ci.yml`: **perf-lite** (S-tier, 100k rows) checks per-operation budgets quickly on PRs touching engine paths. The full gate lives in `perf.yml` (nightly + release): M-tier (1M/500MB) and L-tier (spill stress), comparing to committed baselines and the SLOs (P1–P4 hard-fail). Runner class is pinned for noise control. Full design in [02-performance-and-benchmarks.md §8](02-performance-and-benchmarks.md).

---

## 9. Stage 7 — Build matrix per OS

`release.yml`, after `ci.yml` is green on the tagged commit. PyInstaller builds run natively on each OS (no cross-compilation).

| OS | Runner | Output |
|---|---|---|
| Windows | `windows-latest` | one-folder + one-file `.exe`, then Inno Setup/NSIS installer |
| macOS | `macos-latest` (arm64 + x86_64 / universal2) | `.app` bundle → DMG |
| Linux | `ubuntu-latest` (build on an older glibc base) | AppImage |

```yaml
  build:
    needs: [ci-complete, perf]
    strategy:
      matrix: { os: [windows-latest, macos-latest, ubuntu-latest] }
    runs-on: ${{ matrix.os }}
    steps:
      - uses: actions/checkout@v4
      - uses: astral-sh/setup-uv@v5
      - run: uv sync --frozen
      - run: uv run pyinstaller packaging/pyinstaller/importdoctor.spec
      - uses: actions/upload-artifact@v4
        with: { name: build-${{ matrix.os }}, path: dist/ }
```

PyInstaller hooks for `lxml`, `pyarrow`, `openpyxl`, and bundled `resources/` are defined under `packaging/pyinstaller/hooks/` (see [../08-delivery/01-packaging-and-distribution.md](../08-delivery/01-packaging-and-distribution.md)). A post-build smoke launch (offscreen) verifies the frozen app starts.

---

## 10. Stage 8 — Package, sign & notarize

| OS | Steps |
|---|---|
| Windows | Build Inno Setup/NSIS installer; **Authenticode** sign `.exe` + installer (`signtool` / EV cert in HSM); timestamp |
| macOS | `codesign` `.app` with hardened runtime + entitlements; build DMG; **notarize** via `notarytool`; **staple** ticket |
| Linux | Build AppImage; detached **GPG** signature + SHA-256 sums |

All artifacts get SHA-256 checksums. Signing material comes from CI secrets/HSM only (§13). Unsigned artifacts are never published.

---

## 11. Stage 9 — Release & auto-update

1. Collect signed artifacts + checksums from all OS jobs.
2. Create the GitHub Release for the tag; attach installers/DMG/AppImage + `SHA256SUMS`.
3. Generate release notes from Conventional Commits / `CHANGELOG.md`.
4. Run `scripts/update_manifest.py` to produce the **signed static auto-update JSON manifest** (version, per-OS URLs, sizes, SHA-256, signature) and publish it to the CDN.

The update manifest is the input to the in-app auto-updater, which checks it, verifies the signature, downloads, and applies on next launch — the **only** optional network call, user-disablable, preserving the offline guarantee. See [../08-delivery/02-auto-update.md](../08-delivery/02-auto-update.md) and [../08-delivery/01-packaging-and-distribution.md](../08-delivery/01-packaging-and-distribution.md).

---

## 12. Caching strategy

- **Dependencies:** `uv` cache keyed on `uv.lock` hash + OS + Python version; `--frozen` install guarantees the lock is authoritative.
- **Tooling:** `ruff`/`mypy` caches keyed on config + source hash for fast incremental static checks.
- **Benchmark datasets:** generated, not cached (deterministic + seeded), but generators may cache to the runner temp dir within a job.
- **Build artifacts:** passed between stages via `upload-artifact`/`download-artifact`, not long-lived cache.
- Caches are scoped per-OS to avoid cross-platform poisoning; keys include a manual bump suffix for forced invalidation.

---

## 13. Secrets & signing keys

- Signing certs/keys (Windows Authenticode, Apple Developer ID + notarization credentials, GPG) live **only** in GitHub Actions encrypted secrets / a dedicated HSM/KMS — never in the repo, never in logs (per [../06-development/02-coding-standards.md §14](../06-development/02-coding-standards.md)).
- Signing/notarization steps run only on protected `release.yml` triggered by tags from `main`/`release/*`, restricted via environment protection rules and required reviewers.
- Update-manifest signing key is separate from code-signing keys (key separation/rotation policy documented with auto-update).
- No third-party action handles secrets without pinning to a commit SHA.

---

## 14. Branch protections

`main` (and `release/*`):
- PR required; **no direct pushes**; linear history (squash merge with Conventional Commit title).
- Required status checks (must be green): static gates, unit (all 3 OS), integration, UI, golden, perf-lite. Releases additionally require the full perf gate.
- ≥ 1 approving review; **2 reviews** for changes to `domain`, `domain/ports.py`, the SDK public surface, security code, or CI/signing config.
- "Up to date with base" required; conversation resolution required.
- Tags `v*` are protected; only release automation/maintainers may create them.

---

## 15. Versioning scheme

- **Semantic Versioning (`MAJOR.MINOR.PATCH`)** for the application; tags `vX.Y.Z` drive `release.yml`. Pre-releases as `vX.Y.Z-rc.N` (beta/RC channel).
- The **Plugin SDK** (`importdoctor_sdk`) is versioned **independently** with its own SemVer and an `__api_version__`; a breaking plugin-contract change is a **major** SDK bump and is checked against each plugin's `plugin.toml` `api_version` at load (see [../04-plugins/02-plugin-sdk.md](../04-plugins/02-plugin-sdk.md)).
- Version source of truth in `pyproject.toml`; `CHANGELOG.md` (Keep a Changelog) is curated from Conventional Commits and becomes the release notes and the update manifest's notes field.
- Release channels: `stable` and `beta`, each with its own update manifest, so the auto-updater can target a channel (see [../08-delivery/02-auto-update.md](../08-delivery/02-auto-update.md)).

---

## 16. Open questions / future

- Whether to add a separate **macOS universal2** vs. dual-arch artifact strategy long-term.
- **SBOM** generation (CycloneDX) and provenance/SLSA attestation attached to releases.
- A staged/percentage **rollout** mechanism in the update manifest for gradual releases.
- Self-hosted pinned runners for the performance gate to further reduce timing noise.
- Reproducible-build verification for the frozen artifacts.
