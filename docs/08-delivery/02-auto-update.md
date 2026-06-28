# Auto-Update

**Document:** 08-delivery/02-auto-update.md
**Status:** Draft v1.0
**Last updated:** 2026-06-28
**Related:** [01-packaging-and-distribution.md](01-packaging-and-distribution.md), [03-licensing.md](03-licensing.md), [04-release-roadmap.md](04-release-roadmap.md), [../02-architecture/11-security-and-privacy.md](../02-architecture/11-security-and-privacy.md), [../02-architecture/10-configuration.md](../02-architecture/10-configuration.md), [../02-architecture/05-concurrency-and-threading.md](../02-architecture/05-concurrency-and-threading.md)

## Purpose

This document specifies Import Doctor's auto-update mechanism: a **signed static JSON manifest**
served from a CDN, an optional and user-disablable version check, signature-verified downloads,
and a **staged apply on next launch** with rollback. The update check is the **only** optional
network call the application ever makes; everything else remains fully offline, preserving the
product's privacy guarantee ([../02-architecture/11-security-and-privacy.md](../02-architecture/11-security-and-privacy.md)).

---

## Table of Contents

1. [Design principles](#1-design-principles)
2. [Offline guarantee and user control](#2-offline-guarantee-and-user-control)
3. [Architecture overview](#3-architecture-overview)
4. [The signed update manifest](#4-the-signed-update-manifest)
5. [Signature & trust model](#5-signature--trust-model)
6. [Update lifecycle (sequence)](#6-update-lifecycle-sequence)
7. [Download and verification](#7-download-and-verification)
8. [Staged apply on next launch](#8-staged-apply-on-next-launch)
9. [Rollback](#9-rollback)
10. [Release channels](#10-release-channels)
11. [Per-OS apply mechanics](#11-per-os-apply-mechanics)
12. [Update UX](#12-update-ux)
13. [Configuration keys](#13-configuration-keys)
14. [Security analysis](#14-security-analysis)
15. [Failure modes and edge cases](#15-failure-modes-and-edge-cases)
16. [Open questions / Future](#16-open-questions--future)

---

## 1. Design principles

| Principle | Implication |
|-----------|-------------|
| **Offline-first is sacred** | Updating is opt-in/controllable; the app is fully functional with networking permanently off. |
| **No silent code execution** | Downloaded payloads are never executed in the running process. They are verified, staged, and applied by a controlled launcher on next start. |
| **Verify before trust** | Manifest signature → artifact hash → OS code signature, in that order, before anything is staged. |
| **Static & dumb server** | The server hosts only static files (manifest + artifacts) on a CDN. No update server logic, no per-user tracking, no required account. |
| **No phone-home / no telemetry** | The version check sends no user data, no license info, no identifiers beyond what an ordinary HTTPS GET requires. |
| **Reversible** | Every applied update keeps the previous version recoverable (rollback). |

---

## 2. Offline guarantee and user control

The update check is the single optional outbound request. It is governed by config
([../02-architecture/10-configuration.md](../02-architecture/10-configuration.md)):

- **Default:** update checks **enabled** but never block app usage and never run during data
  work; checks are throttled (at most once per `update.check_interval_hours`).
- Users (and enterprise admins) can set `update.enabled = false` to disable **all** network
  activity. With it off, the app makes zero network calls, ever.
- A visible Preferences toggle and a first-run consent prompt ("Allow Import Doctor to check
  for updates? You can change this anytime.") make the behavior explicit.
- Enterprise: the toggle is policy-lockable (e.g., a machine-wide config file / registry key)
  so IT can disable updates fleet-wide and manage versions themselves.

> No license information is transmitted during the update check. Licensing is validated
> entirely offline ([03-licensing.md](03-licensing.md)); updates and licensing are decoupled.

---

## 3. Architecture overview

```
                       (only optional network call)
   App (offline core) ───────────HTTPS GET───────────►  CDN
        │                                                 ├── stable/manifest.json   (+ .sig)
        │  UpdateService (application layer)              ├── beta/manifest.json     (+ .sig)
        │   ├─ check()      → fetch+verify manifest       └── artifacts/...
        │   ├─ download()   → fetch+verify artifact            ImportDoctor-Setup-1.2.0-win-x64.exe
        │   ├─ stage()      → place verified payload          Import-Doctor-1.2.0-macos-universal.dmg
        │   └─ schedule()   → mark "apply on next launch"     Import_Doctor-1.2.0-x86_64.AppImage
        │
        ▼
   Launcher / updater helper (runs at startup, before Qt UI)
        └─ if staged update present & verified → apply → rollback-on-failure → launch app
```

The `UpdateService` lives in the **application layer** behind an `Updater` port, so the domain
core never depends on networking (respects the hexagonal dependency rule —
[ADR-002](../09-adr/ADR-002-hexagonal-architecture.md)). Network and file I/O are confined to
an infrastructure adapter. All network/download work runs on a `QThread` worker via the
`TaskManager` ([../02-architecture/05-concurrency-and-threading.md](../02-architecture/05-concurrency-and-threading.md),
[ADR-005](../09-adr/ADR-005-threading-model.md)) so the UI never blocks.

---

## 4. The signed update manifest

A small static JSON file per channel, e.g. `https://cdn.importdoctor.app/stable/manifest.json`,
accompanied by a detached signature `manifest.json.sig`.

```json
{
  "manifest_version": 1,
  "channel": "stable",
  "generated_at": "2026-06-28T10:00:00Z",
  "latest": {
    "version": "1.2.0",
    "released_at": "2026-06-25T00:00:00Z",
    "min_supported_from": "1.0.0",
    "mandatory": false,
    "release_notes_url": "https://importdoctor.app/releases/1.2.0",
    "release_notes_summary": "JSON/XML import, plugin SDK, auto-update, licensing tiers.",
    "artifacts": [
      {
        "os": "windows", "arch": "x64", "kind": "installer",
        "url": "https://cdn.importdoctor.app/artifacts/ImportDoctor-Setup-1.2.0-win-x64.exe",
        "size": 412874240,
        "sha256": "9f2c…",
        "signed": true
      },
      {
        "os": "macos", "arch": "universal", "kind": "dmg",
        "url": "https://cdn.importdoctor.app/artifacts/Import-Doctor-1.2.0-macos-universal.dmg",
        "size": 458211328,
        "sha256": "1ab4…",
        "signed": true, "notarized": true
      },
      {
        "os": "linux", "arch": "x86_64", "kind": "appimage",
        "url": "https://cdn.importdoctor.app/artifacts/Import_Doctor-1.2.0-x86_64.AppImage",
        "size": 401739776,
        "sha256": "77de…",
        "signed": true
      }
    ]
  }
}
```

| Field | Meaning |
|-------|---------|
| `manifest_version` | Schema version of the manifest itself (lets us evolve format) |
| `channel` | `stable` or `beta` ([§10](#10-release-channels)) |
| `latest.version` | Newest available version on this channel (semver) |
| `min_supported_from` | Oldest version that may upgrade directly to `latest` (else chain/full reinstall) |
| `mandatory` | If true, app strongly prompts/blocks continued use of a deprecated version (used rarely, e.g. critical security fix) |
| `artifacts[].sha256` | Integrity hash verified post-download ([§7](#7-download-and-verification)) |
| `artifacts[].signed` / `notarized` | Reflects OS-level signing/notarization from [01-packaging](01-packaging-and-distribution.md) |

The manifest is produced by the release pipeline ([../07-quality/03-ci-cd.md](../07-quality/03-ci-cd.md))
which fills in hashes/sizes from the built artifacts ([01-packaging §14](01-packaging-and-distribution.md)).

---

## 5. Signature & trust model

| Element | Mechanism |
|---------|-----------|
| Signing key | An **offline asymmetric private key** (Ed25519 recommended; RSA-PSS acceptable) held by the release team, never on the CDN or in CI secrets if avoidable (sign as a gated manual/HSM step). |
| Public key | **Embedded in the application binary** at build time (pinned). The app trusts only this key. |
| What is signed | The **canonicalized manifest bytes** → detached signature `manifest.json.sig`. |
| Verification | The app downloads manifest + `.sig`, verifies the signature against the embedded public key **before parsing/trusting any field**. |
| Artifact integrity | Each artifact's `sha256` is in the signed manifest → signing the manifest transitively authenticates artifacts. |
| OS signature | After hash check, the app/launcher additionally relies on the OS verifying the installer/app signature on apply (Authenticode / Gatekeeper). Defense in depth. |
| Key rotation | A new public key can be shipped in a new app version; to rotate we may dual-sign manifests (old+new) during a transition window. |

This uses `cryptography` (bundled — see [01-packaging §6](01-packaging-and-distribution.md))
for signature verification.

---

## 6. Update lifecycle (sequence)

```
[startup launcher]
   1. Is a staged+verified update pending?  ── yes ──► apply (see §8) ─► (success) launch new
   2. no → launch app normally                                          (failure) rollback, launch old

[during session, throttled, background QThread]
   3. update.enabled? ── no ──► stop (fully offline)
   4. GET <channel>/manifest.json  +  manifest.json.sig
   5. verify signature against embedded public key ── fail ──► abort, log, no UI nag
   6. parse manifest; compare latest.version vs current ── not newer ──► done (silent)
   7. newer → notify user (non-modal) per UX (§12)
   8. user chooses Download ── no ──► remember "remind later"/"skip version"
   9. download artifact for this OS/arch (resumable) on worker thread, with progress
  10. verify sha256 == manifest value ── mismatch ──► discard, error, do NOT stage
  11. (where possible) verify OS code signature of payload ── fail ──► discard
  12. stage payload to <data-dir>/update/ and write a verified "pending apply" marker
  13. prompt: "Update ready — restart now or on next launch"
[on next launch] → step 1
```

---

## 7. Download and verification

| Step | Detail |
|------|--------|
| Transport | HTTPS only; modern TLS; certificate validation **on** (no `verify=False`). |
| Resumable | Downloads support HTTP range resume into a `.part` file in `<data-dir>/update/`; safe across app restarts. |
| Progress & cancel | Reported via worker signals (`progress(int)`); cancellable via the cancellation token ([ADR-005](../09-adr/ADR-005-threading-model.md)). |
| Integrity | Compute SHA-256 of the completed download; compare to the **manifest's signed** value. Mismatch ⇒ delete and report; never stage. |
| Authenticity | Manifest signature already establishes authenticity of the hash; OS signature check on apply is the second layer. |
| Atomicity | Verified payload is moved (atomic rename) into the staging location only after all checks pass. |
| Disk safety | Check free space before download; clean up partial/old payloads. |

---

## 8. Staged apply on next launch

The running application **never overwrites itself in place** while executing. Instead:

1. A verified payload + a signed-by-us "pending apply" marker (recording version, expected
   hash, channel) is placed in `<data-dir>/update/`.
2. On next startup, a small **launcher/updater step runs before the Qt UI loads**:
   - Re-verify the staged payload's hash and the marker.
   - Apply per-OS ([§11](#11-per-os-apply-mechanics)).
   - On success: clear the marker, record the new version, launch the new app, archive the
     previous version for rollback.
   - On failure: roll back ([§9](#9-rollback)), clear/quarantine the marker, launch the last
     known-good version, surface a non-fatal error.
3. **No code from the payload runs until the OS has validated its signature** (installer
   launch / app replacement), satisfying the "no silent code exec" principle.

> User data, config, license, plugins, and sessions live in the data dir and are untouched by
> apply ([01-packaging §10–12](01-packaging-and-distribution.md)). Settings migration, if
> needed, happens inside the freshly launched new version.

---

## 9. Rollback

| Trigger | Behavior |
|---------|----------|
| Apply step fails (copy/replace error, signature invalid at apply time) | Restore the archived previous version; mark the staged update as bad; launch previous version. |
| New version crashes on startup N times (crash-loop sentinel) | A startup counter detects repeated early crashes of a just-applied version and offers/automatically reverts to the previous archived version. |
| User-initiated | "Revert to previous version" available if the prior version archive exists. |

Mechanics: the previous one-folder build (Windows/Linux) or `.app` (macOS) is retained as
`<install-or-archive>/previous/` until the new version has launched successfully at least once,
then pruned (keep at most one prior version to bound disk use).

---

## 10. Release channels

| Channel | Audience | Manifest |
|---------|----------|----------|
| **stable** | Default for all users | `stable/manifest.json` |
| **beta** | Opt-in early adopters | `beta/manifest.json` |

- The active channel is a config key (`update.channel`, default `stable`).
- Switching to `stable` from `beta` will **not** downgrade automatically; the user keeps their
  (newer) beta build until stable catches up (no destructive downgrade), unless they explicitly
  request a downgrade.
- Beta builds carry the same signing/verification guarantees; only the manifest URL differs.
- A future `nightly`/`canary` channel is possible but out of scope for now.

---

## 11. Per-OS apply mechanics

| OS | Apply mechanism | Notes |
|----|-----------------|-------|
| **Windows** | Launch the signed installer silently (`/SILENT` Inno Setup) to upgrade in place, or for per-user installs replace the one-folder bundle via the launcher. If installed under `Program Files`, apply requires elevation — the staged step requests UAC once, or we direct the user to run the downloaded signed installer. | Authenticode verified by OS on launch. |
| **macOS** | The DMG/`.app` cannot self-replace while running; the launcher (or a tiny helper) swaps the `.app` in `/Applications` on next launch, then relaunches. Alternatively guide the user to mount the DMG and drag-replace. | Gatekeeper validates the stapled notarization offline. |
| **Linux (AppImage)** | Replace the AppImage file with the new verified one (the AppImage is a single file); set executable bit; relaunch. Optionally integrate with `AppImageUpdate`/zsync for delta downloads (Future). | GPG signature checked against published key. |
| **Linux (Flatpak, future)** | **In-app updater disabled** — Flatpak owns updates ([01-packaging §9.2](01-packaging-and-distribution.md)). |

In all cases the actual binary replacement / installer execution is performed by the
launcher **outside** the main running process, and only after signature verification.

---

## 12. Update UX

Principles: **never interrupt data work**, never auto-restart, never nag aggressively.

| Moment | UX |
|--------|----|
| First run | Consent prompt for enabling update checks (with privacy explanation). |
| Newer version found | Non-modal, dismissible banner/notification: "Import Doctor 1.2.0 is available." with *Release notes*, *Download*, *Skip this version*, *Remind me later*. |
| Downloading | Progress shown in a subtle status area; cancellable; continues in background. |
| Ready to apply | "Update downloaded. Restart now to install, or it will install next time you start Import Doctor." Buttons: *Restart now* / *Later*. |
| Mandatory update | Stronger messaging; for critical security fixes the app may refuse to continue on the old version (rare; `mandatory: true`). |
| Manual check | Help → "Check for updates…" performs an immediate check regardless of throttle. |
| Offline / disabled | If `update.enabled=false`, no UI appears and no requests are made. |
| Failure | Non-fatal toast/dialog: "Couldn't check for updates" / "Update failed; previous version restored." Detail to log only. |

Release notes open in the user's browser (`release_notes_url`) — the only browser hand-off;
the app itself never embeds a web view.

---

## 13. Configuration keys

Stored via the `ConfigStore` ([../02-architecture/10-configuration.md](../02-architecture/10-configuration.md)).

| Key | Type | Default | Meaning |
|-----|------|---------|---------|
| `update.enabled` | bool | `true` | Master switch for all update network activity |
| `update.channel` | enum(`stable`,`beta`) | `stable` | Which manifest to read |
| `update.check_interval_hours` | int | `24` | Minimum hours between automatic checks |
| `update.auto_download` | bool | `false` | If true, download (still apply-on-launch) without asking |
| `update.last_check_at` | timestamp | — | Throttle bookkeeping |
| `update.skipped_version` | string | — | Version the user chose to skip |
| `update.last_applied_version` | string | — | For rollback / crash-loop detection |
| `update.policy_locked` | bool | `false` | Enterprise: hide/lock the toggle (admin-managed) |

---

## 14. Security analysis

| Threat | Defense |
|--------|---------|
| **Malicious/forged manifest** (DNS hijack, compromised CDN) | Manifest is signed; app verifies against an **embedded public key** before trusting any field. A forged manifest fails verification. |
| **Tampered artifact** | SHA-256 in the **signed** manifest; mismatch ⇒ discarded. Plus OS code-signature check on apply. |
| **TLS MITM** | HTTPS with certificate validation enforced; (optional) cert/public-key pinning to the CDN. |
| **Downgrade attack** (serve old vulnerable version) | App refuses to "update" to a version ≤ current; `min_supported_from` and `mandatory` guide upgrade chains. |
| **Silent code execution** | Payloads are never `exec`'d in-process; applied only by the launcher after OS-signature validation. |
| **Privacy leak via update check** | Plain HTTPS GET; no license/user/file data sent; user can disable entirely; no telemetry ([../02-architecture/11-security-and-privacy.md](../02-architecture/11-security-and-privacy.md)). |
| **Signing key compromise** | Key kept offline/HSM; rotation via dual-signed manifests + new embedded key in a future build. |
| **Rollback/replay of a revoked build** | Manifest `generated_at` + version monotonicity checks; a revoked version can be excluded by a new signed manifest. |

---

## 15. Failure modes and edge cases

| Case | Handling |
|------|----------|
| No network / CDN unreachable | Silent for auto-checks; "couldn't check" only on manual check. App fully usable. |
| Manifest signature invalid | Abort, log, **no** user-facing update offered (treated as if no update). Possible tampering alert in logs. |
| Partial download / interrupted | Resume via `.part`; if corrupt, restart download; hash gate prevents bad apply. |
| Hash mismatch | Discard, error, retry once, then give up for this session. |
| Disk full | Pre-flight space check; clear failure message; no partial apply. |
| Apply fails / power loss mid-apply | Atomic swap + rollback archive; launcher restores previous version. |
| New version crash-loops | Crash-loop sentinel auto-reverts ([§9](#9-rollback)). |
| Insufficient privileges to write install dir | Per-user install path, or hand off to the signed installer requiring one elevation prompt. |
| User on metered connection | `auto_download=false` default avoids surprise large downloads; size shown before download. |
| Manifest `manifest_version` newer than app understands | App ignores unknown fields, refuses unsafe operations, suggests a manual reinstall. |

---

## 16. Open questions / Future

- **Delta/binary patching** (e.g., zsync for AppImage, courgette-style diffs) to shrink the
  ~400MB full-artifact downloads. Currently full-artifact replace.
- **Background staged apply** (apply silently at idle/shutdown) — deferred; current model is
  apply-on-next-launch for predictability.
- **Public-key pinning** of the CDN certificate — evaluate operational cost vs benefit.
- **Per-platform mandatory-update enforcement** wording and accessibility review.
- **Enterprise internal mirror**: documented option for IT to host the manifest+artifacts on
  an internal server (`update.manifest_base_url` override) for air-gapped/controlled fleets.
