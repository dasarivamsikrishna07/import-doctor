# Licensing

**Document:** 08-delivery/03-licensing.md
**Status:** Draft v1.0
**Last updated:** 2026-06-28
**Related:** [01-packaging-and-distribution.md](01-packaging-and-distribution.md), [02-auto-update.md](02-auto-update.md), [04-release-roadmap.md](04-release-roadmap.md), [../02-architecture/11-security-and-privacy.md](../02-architecture/11-security-and-privacy.md), [../02-architecture/10-configuration.md](../02-architecture/10-configuration.md), [../04-plugins/01-plugin-architecture.md](../04-plugins/01-plugin-architecture.md)

## Purpose

This document specifies Import Doctor's **offline licensing** system: an asymmetric-signed
license file validated **entirely on the user's machine with no phone-home**, a time-limited
trial converting to a perpetual license, three feature tiers (Free / Pro / Enterprise), and
realistic anti-tamper measures. Licensing is fully decoupled from networking and from the
optional update check ([02-auto-update.md](02-auto-update.md)), preserving the offline
guarantee ([../02-architecture/11-security-and-privacy.md](../02-architecture/11-security-and-privacy.md)).

---

## Table of Contents

1. [Principles](#1-principles)
2. [License model overview](#2-license-model-overview)
3. [License file format and fields](#3-license-file-format-and-fields)
4. [Cryptographic signing & verification](#4-cryptographic-signing--verification)
5. [Validation flow](#5-validation-flow)
6. [Trial → perpetual](#6-trial--perpetual)
7. [Tiers and feature gating](#7-tiers-and-feature-gating)
8. [Activation, deactivation, transfer](#8-activation-deactivation-transfer)
9. [Seats / multi-user](#9-seats--multi-user)
10. [Grace and offline behavior](#10-grace-and-offline-behavior)
11. [Storage location](#11-storage-location)
12. [Anti-tamper (realistic)](#12-anti-tamper-realistic)
13. [Architecture & interfaces](#13-architecture--interfaces)
14. [Configuration keys](#14-configuration-keys)
15. [Failure modes and edge cases](#15-failure-modes-and-edge-cases)
16. [Open questions / Future](#16-open-questions--future)

---

## 1. Principles

| Principle | Implication |
|-----------|-------------|
| **No phone-home, ever** | License validity is determined locally from a signed file. The app works on air-gapped machines. Licensing makes **zero** network calls. |
| **Asymmetric trust** | We sign licenses with a private key; the app verifies with an embedded public key. The app can verify but cannot forge. |
| **Offline-first respected** | A valid perpetual license never expires and never requires re-contact. |
| **Honest, not DRM theater** | Reasonable tamper-resistance for honest customers; we don't pretend to stop determined crackers, and we don't degrade UX with hostile DRM. |
| **Fail toward usability for paying users** | Edge cases (clock skew, file corruption) bias toward a grace window, not abrupt lockout. |
| **Privacy** | The license file contains the minimum customer data; nothing is transmitted. |

---

## 2. License model overview

```
  Free tier (no license)         Trial (time-limited)          Paid (perpetual)
  ────────────────────           ──────────────────────        ───────────────────
  Always available.              Signed trial license.         Signed perpetual license.
  Core import/validate/          Full Pro features for N days   Pro or Enterprise tier.
  fix/export of core formats.    (e.g., 14–30). expiry set.     No expiry (perpetual_until
  Limited advanced features.     Converts to Free on expiry.    null). Maintenance window
                                                                 governs which versions it
                                                                 unlocks (see §6).
```

- **Free** runs with **no license file** — the product is offline-usable out of the box for
  core data-quality work.
- **Trial** unlocks Pro features for a fixed period, then gracefully falls back to Free.
- **Pro / Enterprise** are unlocked by a perpetual signed license keyed to the purchased tier.

---

## 3. License file format and fields

A license is a small signed document (JSON payload + detached/embedded signature), distributed
as a `.lic` file (or a copy-pasteable license **key** string = base64 of the same envelope for
easy email delivery).

```json
{
  "payload": {
    "license_id": "ID-2026-0001-AB12",
    "schema_version": 1,
    "edition": "pro",                       // free | pro | enterprise (trial uses pro/enterprise + expiry)
    "type": "perpetual",                    // perpetual | trial
    "customer": {
      "name": "Acme GmbH",
      "email": "billing@acme.example",
      "org_id": "acme"
    },
    "seats": 5,                             // licensed activations (see §9)
    "issued_at": "2026-06-28T00:00:00Z",
    "trial_expires_at": null,               // set only for type=trial
    "maintenance_until": "2027-06-28T00:00:00Z",  // versions released up to this date unlock
    "features": ["json_xml", "schema_editor", "plugin_sdk", "profiles"],  // optional explicit grants
    "notes": ""
  },
  "signature": "ed25519:base64…",           // signs canonicalized payload bytes
  "key_id": "license-key-2026"              // which signing key (for rotation)
}
```

| Field | Purpose |
|-------|---------|
| `license_id` | Unique id; printed in About box; used in support. |
| `edition` | Tier the license unlocks ([§7](#7-tiers-and-feature-gating)). |
| `type` | `perpetual` (no expiry) or `trial` (uses `trial_expires_at`). |
| `customer` | Minimal identity; shown in About; **never transmitted**. |
| `seats` | Number of permitted activations ([§9](#9-seats--multi-user)). |
| `trial_expires_at` | Hard expiry for trials; null for perpetual. |
| `maintenance_until` | Perpetual license unlocks any app version **released on/before** this date; newer major versions require renewal (industry-standard "perpetual license + maintenance window"). |
| `features` | Optional fine-grained feature flags layered on top of the tier. |
| `key_id` | Selects the verification key for rotation. |

---

## 4. Cryptographic signing & verification

| Element | Choice |
|---------|--------|
| Scheme | **Ed25519** (compact, fast) — or RSA-PSS-SHA256 if a longer-lived/HSM-backed key is preferred. |
| Private key | Held offline by the vendor (HSM / secured signing host). Used by the license-generation service at purchase time. **Never** shipped. |
| Public key(s) | **Embedded in the app binary** at build time, indexed by `key_id` (supports rotation: ship multiple public keys). |
| Signed bytes | The **canonicalized `payload`** (stable key ordering, UTF-8) — not the whole envelope — so signature is deterministic. |
| Verification | Uses `cryptography` (bundled, see [01-packaging §6](01-packaging-and-distribution.md)). The app verifies `signature` over `payload` with the public key named by `key_id`. |
| Tamper outcome | Any payload edit invalidates the signature → license rejected → app reverts to Free (or grace, [§10](#10-grace-and-offline-behavior)). |

> Because verification is asymmetric, a leaked **public** key (it's in every binary anyway)
> does not let anyone forge licenses. Only the private key can mint valid licenses.

---

## 5. Validation flow

```
[startup, fully local]
 1. Locate license file in <data-dir>/license/license.lic  (see §11)
 2. none found?  → run as FREE tier  (or first-run trial offer)
 3. parse envelope; select public key by key_id ── unknown key_id ──► reject → Free
 4. verify Ed25519 signature over canonical payload ── invalid ──► reject → Free (log tamper)
 5. check schema_version supported ── too new ──► warn, best-effort
 6. type == trial?
       └─ now > trial_expires_at (+grace)? ── yes ──► trial expired → Free
 7. type == perpetual? → valid indefinitely (no expiry); maintenance_until only gates which
       app versions it unlocks (see §6) — never disables an already-installed allowed version
 8. resolve effective tier + feature set → publish to LicenseService → UI gates update
```

Validation is performed once at startup and cached for the session; re-validated if the license
file is replaced at runtime (Preferences → enter license). It never blocks on, or performs, any
network I/O.

---

## 6. Trial → perpetual

| Stage | Behavior |
|-------|----------|
| Start trial | First run offers "Start 14-day Pro trial." Generates/installs a **signed trial license** (issued by the vendor at download time, or a locally-installed signed trial token). `type=trial`, `trial_expires_at` set. |
| During trial | Full Pro (configurable: trial may grant Pro or Enterprise) features unlocked. A subtle "Trial: N days left" indicator. |
| Trial expiry | App **does not lock the user out** — it gracefully reverts to **Free** tier (core features remain). A non-blocking prompt offers purchase. No data loss. |
| Purchase | Customer receives a perpetual `.lic` / key by email; installs via Preferences → "Activate license." Replaces the trial license. |
| Perpetual + maintenance | The perpetual license unlocks all app versions released on/before `maintenance_until`. After that date the **currently installed allowed version keeps working forever**; only **newer** releases prompt for renewal. This avoids the anti-pattern of a perpetual license that stops working. |

> Trial integrity: trial expiry uses signed `trial_expires_at` plus anti-rollback clock checks
> ([§12](#12-anti-tamper-realistic)) so a user can't trivially extend the trial by setting the
> clock back.

---

## 7. Tiers and feature gating

Feature availability is the **intersection** of (tier defaults) and (any explicit `features`
grants). Gating is enforced in the **application layer** via a `LicenseService`/`FeatureGate`,
**never** in the pure domain core (the engine stays deterministic and license-agnostic —
[ADR-001](../09-adr/ADR-001-no-ai-in-core.md), [ADR-002](../09-adr/ADR-002-hexagonal-architecture.md)).

| Capability | Free | Pro | Enterprise |
|------------|:----:|:---:|:----------:|
| Import/validate/fix/export CSV, XLSX, XLS | ✅ | ✅ | ✅ |
| JSON / XML import & export | limited¹ | ✅ | ✅ |
| Undo/redo, diff viewer, dark mode | ✅ | ✅ | ✅ |
| Built-in validation rules + auto-fix | ✅ | ✅ | ✅ |
| Bulk-fix / "Fix All" | row-capped² | ✅ | ✅ |
| Duplicate detection (exact) | ✅ | ✅ | ✅ |
| Duplicate **fuzzy** detection + merge UI | — | ✅ | ✅ |
| Schema editor + reusable schemas | — | ✅ | ✅ |
| Health-score dashboard (full drill-down) | basic | ✅ | ✅ |
| Profiles (saved rule/option sets) | — | ✅ | ✅ |
| Export profiles + change-log export | — | ✅ | ✅ |
| Third-party plugins (install & run) | — | ✅ | ✅ |
| **Plugin SDK** (authoring) | — | ✅ | ✅ |
| Priority support | — | ✅ | ✅ |
| Seats / volume licensing | — | 1 | many (§9) |
| Centralized config / policy lock (updates, etc.) | — | — | ✅ |
| Site/floating license options | — | — | ✅ |

¹ Free may allow JSON/XML view but cap export, or vice-versa — final caps tuned per roadmap.
² Free allows bulk fixes up to a row cap (e.g., a few thousand) to demonstrate value.

> Gating is **non-destructive**: locked features are visible but disabled with an "Upgrade to
> Pro" affordance, never hidden in a way that confuses. Opening a Pro-created session/profile in
> Free degrades gracefully (read-only / prompt), never corrupts data.

---

## 8. Activation, deactivation, transfer

Because there is **no server**, "activation" is **license installation**, and seat accounting is
best-effort/offline (honest-customer model):

| Operation | Mechanism |
|-----------|-----------|
| **Activate** | User installs the `.lic` file or pastes the license key in Preferences → Activate. App verifies signature and applies the tier. No network. |
| **Machine binding** (optional, Enterprise) | Optionally the license payload may include a soft device fingerprint policy; default licenses are **not** hardware-locked (offline-first + portability). Enterprise may opt into fingerprint-bound seats. |
| **Deactivate** | Remove the license file (Preferences → "Remove license" or delete `license.lic`). Reverts to Free. Since there's no server, deactivation simply frees the file for use elsewhere. |
| **Transfer** | The same signed license file/key can be moved to another machine (subject to seat count, honor-based offline). This is intentional — portability matters more than lockdown for our buyers. |
| **Renewal / re-issue** | A new signed license (new `maintenance_until`/expiry) is emailed and replaces the old one. |
| **Revocation** | Limited offline: a known-bad `license_id` can be embedded in an app update's revocation list (rarely used; for leaked keys). This is the only "online-ish" touchpoint and rides the normal update channel, never a license phone-home. |

---

## 9. Seats / multi-user

- `seats` in the payload states how many concurrent activations the customer purchased.
- With no server, seat enforcement is **honor-based** for Pro and **policy/fingerprint-based**
  (optional) for Enterprise.
- Enterprise volume/site licenses may set a high seat count or a `site` flag (unlimited within
  an org), and may be deployed centrally by IT alongside locked config
  ([../02-architecture/10-configuration.md](../02-architecture/10-configuration.md)).
- Floating/network license servers are explicitly **out of scope** (would break offline-first);
  noted as a possible Enterprise add-on in [§16](#16-open-questions--future).

---

## 10. Grace and offline behavior

Bias toward not punishing legitimate users:

| Situation | Behavior |
|-----------|----------|
| Valid perpetual license | Works forever, offline, no checks. |
| License file temporarily unreadable (locked/IO) | Use last-known-good cached validation for a short grace window, then re-prompt. |
| Clock skew / slightly past trial expiry | Small grace window (e.g., a couple of days) before reverting trial → Free, to absorb timezone/clock issues. |
| Corrupted license file | Reject signature; revert to Free with a clear, non-alarming message ("We couldn't read your license — re-activate or contact support"). No data loss. |
| Clock rolled **back** (trial abuse) | Anti-rollback: stored monotonic "highest seen time" ([§12](#12-anti-tamper-realistic)) — if system clock < highest-seen by a large margin, treat trial as suspect (revert to Free) rather than granting extra trial time. |
| Air-gapped machine | Fully supported; nothing about licensing requires connectivity. |

---

## 11. Storage location

Per [01-packaging §10](01-packaging-and-distribution.md), the license lives in the **user data
dir** (not the immutable install dir, so reinstall/upgrade preserves it):

```
<data-dir>/ImportDoctor/license/
├── license.lic            # the signed license envelope
└── license.state          # local, integrity-protected: last-known-good + monotonic time marker
```

| Item | Notes |
|------|-------|
| `license.lic` | The signed file as delivered. Human-inspectable (it's signed, not secret). |
| `license.state` | App-managed bookkeeping (anti-rollback time marker, cached validation). Integrity-checked; tampering invalidates and forces re-validation, biasing safe. |
| Preserved on uninstall | By default uninstall does **not** delete the license ([01-packaging §12](01-packaging-and-distribution.md)). |
| Permissions | Stored under the user's profile; standard user-only permissions. |

---

## 12. Anti-tamper (realistic)

We aim for "raises the bar against casual tampering and honest mistakes," **not** unbreakable
DRM. Documented honestly:

| Measure | What it stops | What it does **not** stop |
|---------|---------------|---------------------------|
| Asymmetric signature on payload | Editing edition/seats/expiry; forging licenses | A cracker patching the **verifier** in the binary |
| Embedded public key + `key_id` rotation | Swapping in attacker keys | Recompiling/patching the binary |
| Anti-rollback monotonic time marker | Trivial trial extension via clock reset | A user who fully resets state/VM |
| Integrity-checked `license.state` | Hand-editing cached validation | Determined reverse engineering |
| Tamper logging (local only) | — | (telemetry would violate offline; we don't) |
| Optional binary hardening | Casual binary edits | Skilled crackers |

**Explicit non-goals:** no rootkit-style protection, no constant integrity self-checks that hurt
performance, no online activation requirement, no hostile lockouts. Our economic model assumes
honest business customers (accountants/HR/analysts/consultants) who buy because the tool is
useful and supported — piracy resistance is "good enough," not absolute.

---

## 13. Architecture & interfaces

Licensing lives behind ports/services, respecting the dependency rule
([ADR-002](../09-adr/ADR-002-hexagonal-architecture.md)). The **domain core never sees
licensing**; only the application/UI layers gate features.

```python
# application layer (illustrative signatures — not full code)

class LicenseStatus(Enum):
    FREE = "free"; TRIAL = "trial"; PRO = "pro"; ENTERPRISE = "enterprise"
    TRIAL_EXPIRED = "trial_expired"; INVALID = "invalid"

@dataclass(frozen=True)
class LicenseInfo:
    status: LicenseStatus
    edition: str
    customer_name: str | None
    seats: int
    trial_days_left: int | None
    maintenance_until: date | None
    features: frozenset[str]

class LicenseVerifier(Protocol):           # infrastructure adapter implements (uses cryptography)
    def verify(self, envelope: bytes) -> LicenseInfo: ...   # raises LicenseError on bad signature

class LicenseService:                       # application service; single source of truth at runtime
    def current(self) -> LicenseInfo: ...
    def activate(self, envelope: bytes) -> LicenseInfo: ...  # verify + persist to <data-dir>/license
    def deactivate(self) -> None: ...
    def start_trial(self) -> LicenseInfo: ...

class FeatureGate:                          # consulted by UI/services before exposing gated features
    def is_enabled(self, feature: str) -> bool: ...
    def require(self, feature: str) -> None: ...            # raises FeatureLockedError (→ upgrade prompt)
```

- `FeatureGate` is queried by UI to enable/disable controls and by application services before
  running gated operations (e.g., fuzzy-merge, schema editor, plugin SDK).
- Plugins ([../04-plugins/01-plugin-architecture.md](../04-plugins/01-plugin-architecture.md))
  themselves are a gated capability (Pro+), but a loaded plugin's deterministic rules still run
  through the same engine; licensing gates *availability*, not engine behavior.
- `LicenseError`/`FeatureLockedError` are typed domain-adjacent exceptions surfaced as
  plain-language dialogs ([../02-architecture/07-error-handling-and-logging.md](../02-architecture/07-error-handling-and-logging.md)).

---

## 14. Configuration keys

| Key | Type | Default | Meaning |
|-----|------|---------|---------|
| `license.path` | path | `<data-dir>/license/license.lic` | Override license location (enterprise central deploy) |
| `license.trial_started_at` | timestamp | — | Bookkeeping for trial UX |
| `license.last_validated` | timestamp | — | Cached validation time |
| `license.highest_seen_time` | timestamp | — | Anti-rollback monotonic marker |
| `license.cached_status` | enum | `free` | Last-known-good status for grace window |

(Sensitive bookkeeping lives in integrity-protected `license.state`, mirrored to config only as
needed. See [../02-architecture/10-configuration.md](../02-architecture/10-configuration.md).)

---

## 15. Failure modes and edge cases

| Case | Handling |
|------|----------|
| No license present | Free tier; offer trial. |
| Signature invalid / corrupted | Reject → Free; clear non-alarming message; log locally. |
| Unknown `key_id` (older app, newer key) | Reject that license; suggest updating the app; remain Free/previous. |
| `schema_version` newer than app | Best-effort parse of known fields; warn; prefer to honor rather than reject if signature is valid. |
| Trial expired | Graceful revert to Free; non-blocking purchase prompt; no lockout, no data loss. |
| Clock far in the past | Anti-rollback marker prevents trial reset abuse; bias to Free. |
| License moved between machines beyond seat count | Honor-based; no hard block (Pro). Enterprise may fingerprint. |
| Perpetual license, app upgraded past `maintenance_until` | New version prompts for renewal; the previously-allowed installed version keeps working. |
| Revoked leaked key | Revocation list shipped via app update excludes that `license_id`. |
| Pro session opened in Free | Read-only / graceful degradation; never corrupts data. |
| Network completely off | Zero impact — licensing is offline by design. |

---

## 16. Open questions / Future

- **Floating/network license server** for large Enterprise deployments (optional, would be an
  explicitly online add-on; must not affect the default offline path).
- **Hardware-fingerprint-bound seats** as an Enterprise opt-in (privacy-reviewed).
- **In-app purchase / activation portal** hand-off to a website (browser, like release notes)
  vs. email delivery — UX decision.
- **Plugin marketplace licensing** (paid third-party plugins) — interaction with our tiers.
- **Education / nonprofit free tiers** and the signed-license workflow for them.
- Final tuning of exact Free-tier caps (row caps, JSON/XML limits) per
  [04-release-roadmap.md](04-release-roadmap.md).
