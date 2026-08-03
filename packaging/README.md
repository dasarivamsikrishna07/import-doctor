# Packaging & Installers (Module 36)

Build tooling for shipping Import Doctor as a native desktop app on Windows, macOS, and Linux.
Application logic is complete and tested; **code-signing certificates, notarization credentials,
and the update/license keys are release secrets supplied at build time** (delivery decision #6) —
they are never committed.

## Prerequisites

```bash
pip install pyinstaller
```

## One-folder bundle (all platforms)

```bash
pyinstaller packaging/importdoctor.spec
# → dist/ImportDoctor/  (run ./dist/ImportDoctor/ImportDoctor)
```

## Per-platform installers

| Platform | Tool | Script | Signing (release secret) |
|---|---|---|---|
| Windows | Inno Setup / NSIS | `build_windows.ps1` | Authenticode cert (`SIGN_PFX`, `SIGN_PW`) |
| macOS | `hdiutil` (.dmg) + `codesign` + `notarytool` | `build_macos.sh` | Developer ID + notarization (`AC_*`) |
| Linux | AppImage (`appimagetool`) | `build_linux.sh` | optional detached GPG |

Each script builds the PyInstaller bundle, packages it, and — **only if** the signing secrets are
present in the environment — signs/notarizes. Without secrets they still produce an unsigned
artifact for local testing.

## Auto-update artifacts

Releases also publish a signed `manifest.json` (+ `manifest.json.sig`) per channel; see
[`docs/08-delivery/02-auto-update.md`](../docs/08-delivery/02-auto-update.md). The manifest is
signed offline with the vendor Ed25519 private key (release secret); the app bundles only the
public key and verifies before trusting (see `infrastructure/update/`).
