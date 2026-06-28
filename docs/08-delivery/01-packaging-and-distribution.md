# Packaging and Distribution

**Document:** 08-delivery/01-packaging-and-distribution.md
**Status:** Draft v1.0
**Last updated:** 2026-06-28
**Related:** [02-auto-update.md](02-auto-update.md), [03-licensing.md](03-licensing.md), [04-release-roadmap.md](04-release-roadmap.md), [../07-quality/03-ci-cd.md](../07-quality/03-ci-cd.md), [../02-architecture/10-configuration.md](../02-architecture/10-configuration.md), [../02-architecture/11-security-and-privacy.md](../02-architecture/11-security-and-privacy.md)

## Purpose

This document specifies how Import Doctor is packaged into self-contained, installable
artifacts for Windows, macOS, and Linux using **PyInstaller**, and how those artifacts are
signed, installed, and laid out on disk. It is the authoritative reference for the build and
release pipeline ([../07-quality/03-ci-cd.md](../07-quality/03-ci-cd.md)) and for the
auto-update mechanism that consumes these artifacts ([02-auto-update.md](02-auto-update.md)).

---

## Table of Contents

1. [Goals and constraints](#1-goals-and-constraints)
2. [Build toolchain](#2-build-toolchain)
3. [PyInstaller strategy: one-folder vs one-file](#3-pyinstaller-strategy-one-folder-vs-one-file)
4. [The spec file and hidden imports](#4-the-spec-file-and-hidden-imports)
5. [Bundling Qt, plugins, and resources](#5-bundling-qt-plugins-and-resources)
6. [Bundling native/binary Python dependencies](#6-bundling-nativebinary-python-dependencies)
7. [Windows packaging](#7-windows-packaging)
8. [macOS packaging](#8-macos-packaging)
9. [Linux packaging](#9-linux-packaging)
10. [Per-OS data-directory layout](#10-per-os-data-directory-layout)
11. [File associations](#11-file-associations)
12. [Install / uninstall behavior](#12-install--uninstall-behavior)
13. [Build reproducibility](#13-build-reproducibility)
14. [Artifact naming and manifest hand-off](#14-artifact-naming-and-manifest-hand-off)
15. [Failure modes and edge cases](#15-failure-modes-and-edge-cases)
16. [Open questions / Future](#16-open-questions--future)

---

## 1. Goals and constraints

| Goal | Rationale |
|------|-----------|
| **Single self-contained download per OS** | Target users (accountants, HR, analysts) cannot install Python or run `pip`. The artifact must run on a clean machine. |
| **No bundled interpreter conflicts** | PyInstaller freezes a private Python 3.12 runtime; the host machine needs nothing pre-installed. |
| **Offline-first preserved** | The installed app makes **no** network calls except the optional, user-disablable update check ([02-auto-update.md](02-auto-update.md)). Packaging adds no telemetry. |
| **Signed and trusted** | Code signing on Windows and macOS to avoid SmartScreen / Gatekeeper friction for non-technical buyers. |
| **Reproducible** | Same source + pinned deps → byte-stable-enough artifact for auditability ([§13](#13-build-reproducibility)). |
| **Plugin-friendly** | Third-party entry-point plugins ([../04-plugins/01-plugin-architecture.md](../04-plugins/01-plugin-architecture.md)) must be discoverable in a frozen app. See [§5](#5-bundling-qt-plugins-and-resources). |

Non-goals: app-store distribution (Microsoft Store / Mac App Store) is **Future** only — the
sandbox models there conflict with the local-file and plugin model. See [§16](#16-open-questions--future).

---

## 2. Build toolchain

```
source tree (pinned via lockfile)
        │
        ▼
  build venv (python 3.12, deps from lock)   ← clean, per-build
        │
        ▼
     PyInstaller  (importdoctor.spec)
        │
   ┌────┴─────┬───────────────┐
   ▼          ▼               ▼
 Windows     macOS          Linux
 one-folder  .app bundle    one-folder
   │          │               │
   ▼          ▼               ▼
 Inno Setup  codesign +     appimagetool
 installer   notarize +       │
   │         staple → DMG     ▼
   ▼          │            ImportDoctor-x.y.z.AppImage
 signed .exe  ▼
 installer  signed .dmg
```

| Tool | Used for | Pinned version policy |
|------|----------|-----------------------|
| **PyInstaller** | Freezing all three platforms | Pinned in build lock; upgrades gated by a full smoke pass |
| **Inno Setup** (primary) / NSIS (fallback) | Windows installer | Pinned |
| **signtool.exe** + EV/OV cert | Windows code signing | N/A |
| **codesign / notarytool / stapler** (Xcode CLT) | macOS signing + notarization | Xcode CLT pinned per runner image |
| **create-dmg** (or `hdiutil`) | macOS DMG | Pinned |
| **appimagetool** + `linuxdeploy` | Linux AppImage | Pinned |
| **(optional) flatpak-builder** | Linux Flatpak (v1.2+, see [§9](#9-linux-packaging)) | Pinned |

Each platform builds on its **native OS runner** (no cross-compilation) in CI — see
[../07-quality/03-ci-cd.md](../07-quality/03-ci-cd.md). macOS notarization and Windows
signing require the platform's native tooling.

---

## 3. PyInstaller strategy: one-folder vs one-file

PyInstaller supports two output modes. Import Doctor ships **one-folder as the canonical
distribution** (wrapped in a native installer/bundle) and offers **one-file as a secondary
"portable" download**.

| Aspect | One-folder (`--onedir`) | One-file (`--onefile`) |
|--------|-------------------------|------------------------|
| Layout | `dist/ImportDoctor/` with `ImportDoctor` exe + `_internal/` deps | Single executable |
| Startup | **Fast** (no extraction) | **Slow** — self-extracts to a temp dir each launch |
| Disk footprint | Larger on disk | Smaller download, larger temp use |
| Update granularity | Per-file delta possible ([02-auto-update.md](02-auto-update.md)) | Whole-binary replace only |
| Antivirus friction | Lower | **Higher** — self-extracting stubs trip heuristics |
| Plugin install | Plugins drop into a folder beside `_internal` | Awkward (temp dir is ephemeral) |
| Default for | **Windows installer, macOS .app, Linux AppImage interior** | **Portable Windows zip** |

**Decision:** the **installer/bundle artifacts wrap one-folder builds**. One-file is offered
only as an explicitly labeled "portable" Windows zip for users without admin rights. The
macOS `.app` and Linux `AppImage` are themselves single-icon containers built **around** a
one-folder layout (the AppImage internally extracts via FUSE/squashfs; the `.app` is a
directory bundle), giving the UX of "one file" with the startup characteristics of one-folder.

> Rationale: non-technical users perceive `.app`/AppImage/installer as "one thing," while we
> keep fast startup, clean plugin discovery, and delta-friendly updates.

---

## 4. The spec file and hidden imports

A single checked-in `importdoctor.spec` parameterizes all three platforms (branching on
`sys.platform`). Key responsibilities:

```python
# importdoctor.spec  (illustrative — not full build code)
block_cipher = None

a = Analysis(
    ['src/importdoctor/__main__.py'],
    pathex=['src'],
    binaries=collect_dynamic_libs('pyarrow') + collect_dynamic_libs('lxml'),
    datas=[
        ('src/importdoctor/resources/themes', 'importdoctor/resources/themes'),
        ('src/importdoctor/resources/icons',  'importdoctor/resources/icons'),
        ('LICENSE.txt', '.'),
    ],
    hiddenimports=[
        # entry-point plugins & dynamically-imported parsers/exporters
        'importdoctor.infrastructure.parsers.csv_parser',
        'importdoctor.infrastructure.parsers.xlsx_parser',
        'importdoctor.infrastructure.parsers.json_parser',
        'importdoctor.infrastructure.parsers.xml_parser',
        # libs PyInstaller's static analysis misses
        'pyarrow.vendored', 'ijson.backends.yajl2_c', 'charset_normalizer.md__mypyc',
    ],
    hookspath=['build/pyinstaller-hooks'],
    excludes=['tkinter', 'test', 'pytest', 'PySide6.QtQml', 'PySide6.Qt3D*',
              'PySide6.QtWebEngine*'],   # trim Qt modules we never load
)
```

**Why hidden imports matter here:** Import Doctor loads parsers/exporters/rules via
`importlib.metadata.entry_points` and `importlib.import_module` (see
[ADR-003](../09-adr/ADR-003-plugin-entrypoints.md)). PyInstaller's static analyzer cannot
follow dynamic imports, so **every first-party plugin module must be listed as a hidden
import** (or collected via a custom hook that enumerates the entry points). Likewise the C
backends of `ijson` (`yajl2_c`), `pyarrow`, `lxml`, and `charset-normalizer` must be force-
collected. See [ADR-004](../09-adr/ADR-004-parsing-libraries.md) for the library set.

**Excludes:** we deliberately exclude unused heavy Qt modules (QML, Qt3D, WebEngine,
Multimedia) to cut artifact size by hundreds of MB. The app uses **Qt Widgets only** (locked
decision), so QML/WebEngine are never needed.

---

## 5. Bundling Qt, plugins, and resources

### 5.1 Qt runtime

PySide6 ships Qt 6 shared libraries and **Qt plugins** (platform integration, image formats,
styles). PyInstaller's PySide6 hook collects these, but the build verifies the critical set:

| Qt plugin dir | Must include | Symptom if missing |
|---------------|-------------|--------------------|
| `platforms/` | `qwindows.dll` / `libqcocoa.dylib` / `libqxcb.so` | App won't start ("could not find/load the Qt platform plugin") |
| `styles/` | native style | Wrong look on Windows/macOS |
| `imageformats/` | `qico`, `qsvg`, `qjpeg` | Icons/SVG theme assets fail to render |
| `iconengines/` | `qsvgicon` | SVG icons blank |

A post-build smoke test launches the frozen binary headless-ish (offscreen platform plugin)
to confirm Qt initializes. See [../07-quality/03-ci-cd.md](../07-quality/03-ci-cd.md).

### 5.2 Application resources

Themes (QSS + design tokens, see
[../05-ui-ux/02-design-system-and-theming.md](../05-ui-ux/02-design-system-and-theming.md)),
icons, and default schema templates are bundled via the spec `datas`. At runtime they are
resolved relative to the PyInstaller base path:

```python
def resource_base() -> Path:
    # PyInstaller sets sys._MEIPASS (one-file temp) or the _internal dir (one-folder)
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
```

### 5.3 Plugin discovery in a frozen app

Two plugin sources coexist:

1. **First-party (built-in) plugins** — frozen into the bundle; discovered via entry points
   recorded in the bundled `*.dist-info/entry_points.txt`. PyInstaller's
   `copy_metadata('importdoctor')` (and each first-party plugin dist) must be in the spec so
   `importlib.metadata.entry_points` works inside the freeze.
2. **User-installed third-party plugins** — installed **outside** the immutable bundle into a
   writable plugins directory under the user data dir ([§10](#10-per-os-data-directory-layout)).
   The app prepends that directory to discovery (a secondary `entry_points`/manifest scan over
   `<userdata>/plugins/*`). The bundle itself stays read-only and signed.

> Critical: do **not** require users to `pip install` into the frozen interpreter (there is no
> usable pip in a freeze). Third-party plugins are distributed as self-contained directories
> with a `plugin.toml` manifest dropped into `<userdata>/plugins/`. See
> [../04-plugins/03-plugin-lifecycle-and-security.md](../04-plugins/03-plugin-lifecycle-and-security.md)
> and [ADR-003](../09-adr/ADR-003-plugin-entrypoints.md).

---

## 6. Bundling native/binary Python dependencies

The parsing stack ([ADR-004](../09-adr/ADR-004-parsing-libraries.md)) includes packages with
compiled extensions and/or data files that need special handling:

| Dependency | Concern | Handling |
|------------|---------|----------|
| **pyarrow** | Large (~100MB+) C++ libs (`arrow.dll`/`libarrow*`); plugin dirs | `collect_dynamic_libs('pyarrow')`; verify Arrow shared libs land in `_internal`; exclude unused Arrow components (Flight, Gandiva, dataset/parquet if unused) to shrink size |
| **pandas + numpy** | numpy C ext, BLAS | PyInstaller hook handles; verify `numpy.core._multiarray` loads |
| **openpyxl** | Pure Python but lazy imports | Add `openpyxl.cell._writer` etc. as hidden imports if flagged |
| **xlrd** | Pure Python | No special handling |
| **ijson** | Optional C backend `yajl2_c` (else pure-Python fallback) | Force-collect `ijson.backends.yajl2_c`; if libyajl not bundled, app silently uses the slower pure-Python backend — acceptable but log it |
| **lxml** | libxml2/libxslt native libs | `collect_dynamic_libs('lxml')`; on Linux ensure system libxml2 isn't accidentally relied upon — AppImage bundles its own |
| **charset-normalizer** | mypyc-compiled module | Hidden import `charset_normalizer.md__mypyc` |
| **cryptography** (license + update signature verify) | OpenSSL backend (`_cffi_backend`, native) | PyInstaller hook handles; **must** be present — license/update signature checks depend on it ([03-licensing.md](03-licensing.md), [02-auto-update.md](02-auto-update.md)) |

**Size budget:** the dominant contributor is pyarrow + Qt. Target installed footprint
≈ 350–550 MB depending on OS. Trim via Qt module excludes ([§4](#4-the-spec-file-and-hidden-imports))
and pyarrow component pruning. Track artifact size as a CI metric and fail the build on
unexpected growth (> 15% jump).

---

## 7. Windows packaging

### 7.1 Pipeline

```
PyInstaller --onedir  →  dist\ImportDoctor\
        │
        ├─ signtool sign  ImportDoctor.exe  (+ any first-party native helper exes)
        │
        ▼
Inno Setup compile  (importdoctor.iss)  →  ImportDoctor-Setup-x.y.z.exe
        │
        ▼
signtool sign  ImportDoctor-Setup-x.y.z.exe   ← the installer is signed too
```

### 7.2 Code signing

| Item | Choice / note |
|------|---------------|
| Certificate | **OV or EV Authenticode** cert. EV strongly preferred — it gives immediate SmartScreen reputation; OV builds reputation over time/downloads. |
| Algorithm | SHA-256, RFC 3161 timestamp (so signatures remain valid after cert expiry) |
| What is signed | The main `.exe`, any bundled native helper executables, **and** the final installer |
| Key storage | HSM / cloud signing service (EV keys must live on hardware); CI calls the signing service, never holds the private key |

### 7.3 Installer (Inno Setup primary)

`importdoctor.iss` responsibilities:

- Install to `C:\Program Files\Import Doctor\` (per-machine, admin) **or** per-user
  `%LOCALAPPDATA%\Programs\Import Doctor\` (no-admin option).
- Start-menu shortcut; optional desktop shortcut.
- Register file associations ([§11](#11-file-associations)) — optional, user-checkbox.
- Write an uninstaller; record install dir in registry under
  `HKCU\Software\ImportDoctor` / `HKLM\...`.
- Detect and clean a previous version before upgrade (or perform in-place upgrade).
- **Never** touch the user data dir on uninstall unless the user opts in ([§12](#12-install--uninstall-behavior)).

> NSIS is the documented fallback if an Inno Setup limitation is hit; feature parity is
> required (silent-install switches for enterprise deployment via GPO/SCCM).

### 7.4 Antivirus / SmartScreen considerations

PyInstaller binaries are a frequent source of **false positives** and SmartScreen warnings.
Mitigations:

| Mitigation | Effect |
|------------|--------|
| EV code signing | Immediate SmartScreen reputation; biggest single lever |
| Prefer one-folder over one-file for the default install | Self-extracting one-file stubs trigger more heuristic AV hits |
| RFC 3161 timestamping | Avoids "expired signature" distrust |
| Submit installers to Microsoft (and major AV vendors) for false-positive review | Pre-clears reputation before launch day |
| Avoid UPX compression of binaries | UPX-packed exes are heavily flagged by AV — **do not enable UPX** |
| Stable publisher identity | Reputation accrues to the signing identity over releases |

Enterprise deployment: provide silent-install flags and document SHA-256 hashes of installers
so customers can allowlist them.

---

## 8. macOS packaging

### 8.1 Pipeline

```
PyInstaller (--windowed)  →  dist/Import Doctor.app
        │
        ├─ codesign --deep --options runtime --timestamp  (Developer ID Application cert)
        │       (hardened runtime + entitlements)
        ▼
create-dmg  →  Import-Doctor-x.y.z.dmg
        │
        ├─ codesign the DMG
        ├─ xcrun notarytool submit ... --wait      (Apple notarization)
        ▼
xcrun stapler staple  Import-Doctor-x.y.z.dmg   (+ staple the .app)
```

### 8.2 Signing, hardened runtime, entitlements

| Item | Value |
|------|-------|
| Certificate | **Developer ID Application** (for the app) + **Developer ID Installer** if a `.pkg` is ever used |
| Hardened runtime | Required for notarization (`--options runtime`) |
| Entitlements | Minimal. Likely `com.apple.security.cs.allow-unsigned-executable-memory` / `disable-library-validation` **only if** a bundled native lib forces it (pyarrow/lxml). Avoid broad entitlements; document each one's justification. |
| Timestamp | `--timestamp` (secure timestamp) required for notarization |

> Note on `disable-library-validation`: third-party user plugins loaded from outside the
> bundle may require relaxing library validation. Evaluate carefully — prefer signing
> first-party native libs and keeping the entitlement off if possible. Cross-ref
> [../04-plugins/03-plugin-lifecycle-and-security.md](../04-plugins/03-plugin-lifecycle-and-security.md).

### 8.3 Notarization & Gatekeeper

- **Notarization** (`notarytool`) uploads the signed app/DMG to Apple, which scans it and
  returns a ticket. Required for Gatekeeper to allow the app on modern macOS without the
  "unidentified developer" block.
- **Stapling** attaches the notarization ticket to the artifact so first launch works
  **offline** (no Apple round-trip needed by the user) — important for our offline-first
  promise.
- Distribute as a **DMG** with a drag-to-Applications layout (background image + symlink).
- Universal2 build (arm64 + x86_64) is the target so a single DMG covers Apple Silicon and
  Intel; this requires the build deps (pyarrow, etc.) to provide universal2 or both-arch
  wheels, otherwise ship **two** DMGs (arm64, x86_64). Decide per dependency availability.

---

## 9. Linux packaging

### 9.1 AppImage (primary)

```
PyInstaller --onedir  →  AppDir/usr/  (binary + _internal)
        +  AppDir/ImportDoctor.desktop   (launcher metadata)
        +  AppDir/importdoctor.png       (icon)
        +  AppDir/AppRun                 (entry script)
        │
        ▼
appimagetool  →  Import_Doctor-x.y.z-x86_64.AppImage   (chmod +x, run anywhere)
```

| Property | Note |
|----------|------|
| No install needed | User downloads, `chmod +x`, runs. Matches offline/no-admin reality. |
| Self-contained | Bundles Qt + native libs; **build on the oldest supported glibc** (e.g. via a manylike base image) for forward compatibility |
| Signing | AppImages support an embedded GPG signature (`--sign`); publish the public key. No OS-enforced Gatekeeper, so signature is advisory + used by our updater ([02-auto-update.md](02-auto-update.md)) |
| Desktop integration | `.desktop` file enables menu entry + file associations when the user opts into integration (via the optional `AppImageLauncher` or our own first-run prompt) |

### 9.2 Flatpak (optional, v1.2+)

Flatpak is a documented **future/optional** target ([04-release-roadmap.md](04-release-roadmap.md)):

- Pros: sandboxing, Flathub distribution, automatic updates via Flatpak.
- Cons / friction: the Flatpak **sandbox restricts filesystem access** — Import Doctor's whole
  job is reading arbitrary local files, so it needs `--filesystem=home` (or portal-based file
  access), and the **plugin model** (loading user plugins) plus our own auto-updater conflict
  with Flatpak's runtime/update model.
- Decision: ship Flatpak **after** AppImage proves stable, using XDG **Document Portal** for
  file access and **disabling the in-app updater** inside Flatpak (Flatpak owns updates there).

> `.deb` / `.rpm` native packages are explicitly **out of scope** (maintenance cost across
> distro versions); AppImage + optional Flatpak cover the field.

---

## 10. Per-OS data-directory layout

The app stores config, logs, autosave (crash recovery), sessions, license, plugins, and the
update cache **outside** the immutable install location, in OS-appropriate user dirs. Paths
are resolved by a small platform helper (wrapping `QStandardPaths` /
`platformdirs`-style logic). This aligns with
[../02-architecture/10-configuration.md](../02-architecture/10-configuration.md),
[../02-architecture/08-crash-recovery.md](../02-architecture/08-crash-recovery.md), and
[../02-architecture/07-error-handling-and-logging.md](../02-architecture/07-error-handling-and-logging.md).

| Purpose | Windows | macOS | Linux |
|---------|---------|-------|-------|
| Config (`QSettings`) | `%APPDATA%\ImportDoctor\` (+ registry `HKCU\Software\ImportDoctor`) | `~/Library/Preferences/com.itresonance.importdoctor.plist` | `~/.config/ImportDoctor/` |
| Data (sessions, autosave) | `%APPDATA%\ImportDoctor\data\` | `~/Library/Application Support/ImportDoctor/` | `~/.local/share/ImportDoctor/` |
| Cache (update downloads, temp) | `%LOCALAPPDATA%\ImportDoctor\cache\` | `~/Library/Caches/com.itresonance.importdoctor/` | `~/.cache/ImportDoctor/` |
| Logs | `%LOCALAPPDATA%\ImportDoctor\logs\` | `~/Library/Logs/ImportDoctor/` | `~/.local/state/ImportDoctor/logs/` (XDG state) |
| License file | data dir (`license/license.lic`) | data dir | data dir |
| User plugins | data dir (`plugins/`) | data dir (`plugins/`) | data dir (`plugins/`) |

Suggested logical sub-layout under the data dir (all OSes):

```
<data-dir>/ImportDoctor/
├── sessions/            # serialized Session objects (recent sessions)
├── autosave/            # write-ahead journal for crash recovery (atomic temp+rename)
├── profiles/            # saved rule/option profiles
├── schemas/             # user-saved/imported schemas (JSON)
├── plugins/             # user-installed third-party plugins (plugin.toml each)
├── license/license.lic  # signed offline license (see 03-licensing.md)
└── update/              # staged update payload + verified manifest cache
```

All writes to autosave/sessions use **atomic temp-file + rename** ([crash recovery](../02-architecture/08-crash-recovery.md)).

---

## 11. File associations

Import Doctor can register as a handler for the formats it imports (locked format set:
CSV/TSV, XLSX/XLS, JSON, XML). Associations are **always optional** (user opt-in at install
or via Preferences) so we never hijack a user's existing tools (Excel for `.xlsx`, etc.).

| OS | Mechanism | Notes |
|----|-----------|-------|
| Windows | Inno Setup writes `HKCR`/`HKCU\Software\Classes` ProgIDs + `OpenWithProgids` | Default: register as a non-default **"Open with"** handler for `.csv`; never steal `.xlsx` default from Excel unless user insists |
| macOS | `CFBundleDocumentTypes` in `Info.plist` (UTIs: `public.comma-separated-values-text`, `org.openxmlformats.spreadsheetml.sheet`, `public.json`, `public.xml`) | Launch Services picks it up; user sets default via Finder |
| Linux | `.desktop` `MimeType=` (text/csv, application/json, etc.) + `xdg-mime` | Applies only when the AppImage is integrated |

Default behavior: register **CSV/TSV/JSON/XML** as available handlers; leave Excel formats'
default ownership to the user (offer, don't force).

---

## 12. Install / uninstall behavior

| Phase | Behavior |
|-------|----------|
| **Install** | Copy bundle to install dir; create shortcuts; (optional) file associations; record install dir + version. No data dir is created until first run. |
| **Upgrade** | Replace bundle in place (or remove-then-install). **User data dir, license, plugins, sessions, and config are preserved.** Settings are migrated by the app on first launch if the schema version changed. |
| **Uninstall** | Remove the install dir, shortcuts, associations, and registry/Launch Services entries. **By default leave the user data dir intact** (sessions, license, plugins, settings). Offer an explicit checkbox: "Also remove my data, settings, and license." |
| **License on uninstall** | Never deleted by default — reinstalling must not force re-activation. See [03-licensing.md](03-licensing.md). |

Enterprise: installers support silent/unattended install + uninstall switches and respect a
machine-wide install for shared workstations.

---

## 13. Build reproducibility

| Lever | Practice |
|-------|----------|
| **Pinned dependencies** | A committed lockfile pins every transitive dependency by hash. Builds resolve only from the lock. |
| **Pinned toolchain** | PyInstaller, Inno Setup, appimagetool, Xcode CLT versions pinned per CI runner image; runner images are versioned. |
| **Clean build env** | Each release builds in a fresh venv / fresh runner — no developer-machine state. |
| **Deterministic flags** | `PYTHONHASHSEED=0` for the build step; `SOURCE_DATE_EPOCH` set from the release tag's commit date so embedded timestamps are stable; sort inputs where PyInstaller allows. |
| **No UPX** | UPX is non-deterministic across versions and trips AV — disabled. |
| **Recorded build provenance** | Each release records: source commit SHA, lockfile hash, tool versions, and the **SHA-256 of every produced artifact**. Published alongside the update manifest. |
| **Signature is the trust anchor** | Perfect byte-reproducibility across OSes is impractical with native signing/notarization (signatures embed timestamps). The authoritative integrity guarantee is the **signed artifact + SHA-256 in the signed update manifest** ([02-auto-update.md](02-auto-update.md)), not bit-identical rebuilds. |

> We aim for *practical* reproducibility: a rebuild from the same commit + lock yields a
> functionally identical, equivalently-hashed (pre-signature) artifact. Signatures and
> notarization tickets are applied as a final, recorded step.

---

## 14. Artifact naming and manifest hand-off

Canonical artifact names (consumed by the updater):

```
ImportDoctor-Setup-1.2.0-win-x64.exe        # Windows installer (signed)
ImportDoctor-1.2.0-win-x64-portable.zip     # Windows portable (one-file)
Import-Doctor-1.2.0-macos-universal.dmg     # macOS DMG (signed, notarized, stapled)
Import_Doctor-1.2.0-x86_64.AppImage         # Linux AppImage (GPG-signed)
```

For each release the build emits, per artifact: filename, version, channel (stable/beta),
OS/arch, size, **SHA-256**, and signature reference. These feed directly into the signed
static JSON update manifest — see
[02-auto-update.md §manifest schema](02-auto-update.md). The updater verifies the manifest
signature, then verifies each downloaded artifact's SHA-256 and OS signature before staging.

---

## 15. Failure modes and edge cases

| Failure mode | Cause | Mitigation |
|--------------|-------|------------|
| "Could not load Qt platform plugin" | Missing `platforms/` plugin in freeze | Post-build offscreen smoke test ([§5.1](#51-qt-runtime)); explicit collection |
| Dynamic plugin/parser not found at runtime | Dynamic import missed by analyzer | Hidden imports + `copy_metadata` ([§4](#4-the-spec-file-and-hidden-imports)) |
| ijson falls back to slow pure-Python backend | `yajl2_c` not bundled | Force-collect; log backend at startup; not fatal |
| SmartScreen blocks installer | No / weak signing reputation | EV signing + Microsoft FP submission ([§7.4](#74-antivirus--smartscreen-considerations)) |
| Gatekeeper blocks app | Not notarized/stapled | notarytool + stapler in pipeline ([§8.3](#83-notarization--gatekeeper)) |
| AppImage fails on older distro | Built against too-new glibc | Build on oldest supported base image |
| Update can't write into install dir (Program Files) | Permission | Staged update applies via elevated helper or per-user install; or download-and-prompt ([02-auto-update.md](02-auto-update.md)) |
| Antivirus quarantines exe | PyInstaller heuristic FP | No UPX, signing, vendor FP submissions, prefer one-folder |
| Universal2 dependency missing for one arch | No universal wheel | Ship two single-arch DMGs |
| Bundle bloat regression | New transitive dep / Qt module | CI size-budget gate ([§6](#6-bundling-nativebinary-python-dependencies)) |

---

## 16. Open questions / Future

- **Microsoft Store / Mac App Store / Snap:** deferred (sandbox conflicts with local-file +
  plugin + self-update model). Revisit if demand justifies a constrained sandboxed edition.
- **Delta / patch updates** vs full-artifact replace — see [02-auto-update.md](02-auto-update.md).
- **Flatpak** behavior with the plugin system (portal-mediated plugin install) — pilot in v1.2.
- **Reproducible notarization** — track Apple tooling for deterministic ticketing.
- **Per-arch Linux (arm64)** AppImage once user demand appears.
