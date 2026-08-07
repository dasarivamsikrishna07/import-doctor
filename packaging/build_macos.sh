#!/usr/bin/env bash
# Build a macOS .dmg for Import Doctor (Module 36).
# codesign + notarytool run only when AC_SIGN_ID / AC_* notarization creds are set (release
# secrets); otherwise an unsigned .dmg is produced for local testing. Requires: pyinstaller.
#
# NOTE: this script has never been executed on a Mac. The spec now emits ImportDoctor.app, which
# it previously did not — so the .dmg step had nothing to package and this could never have
# succeeded. Treat the first real run as a debugging session, not a release build.
set -euo pipefail
cd "$(dirname "$0")/.."

if [ "$(uname -s)" != "Darwin" ]; then
  echo "error: this builds a macOS .app and .dmg; run it on macOS" >&2
  exit 1
fi

pyinstaller --noconfirm packaging/importdoctor.spec

APP="dist/ImportDoctor.app"
if [ ! -d "$APP" ]; then
  echo "error: PyInstaller did not produce $APP" >&2
  echo "the spec's BUNDLE() step is guarded by sys.platform == 'darwin'" >&2
  exit 1
fi

if [ -n "${AC_SIGN_ID:-}" ]; then
  codesign --deep --force --options runtime --sign "$AC_SIGN_ID" "$APP"
  codesign --verify --strict --verbose=2 "$APP"
else
  echo "AC_SIGN_ID not set; producing an unsigned .app (Gatekeeper will refuse it on another Mac)"
fi

DMG="dist/Import-Doctor-macos-universal.dmg"
hdiutil create -volname "Import Doctor" -srcfolder "$APP" -ov -format UDZO "$DMG"
if [ ! -f "$DMG" ]; then
  echo "error: hdiutil reported success but $DMG is not there" >&2
  exit 1
fi

if [ -n "${AC_APPLE_ID:-}" ] && [ -n "${AC_TEAM_ID:-}" ] && [ -n "${AC_PASSWORD:-}" ]; then
  xcrun notarytool submit "$DMG" \
    --apple-id "$AC_APPLE_ID" --team-id "$AC_TEAM_ID" --password "$AC_PASSWORD" --wait
  xcrun stapler staple "$DMG"
else
  echo "notarization credentials not set; the .dmg is unnotarized"
fi

echo "Built $DMG ($(du -h "$DMG" | cut -f1))"
