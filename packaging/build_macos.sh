#!/usr/bin/env bash
# Build a macOS .dmg for Import Doctor (Module 36).
# codesign + notarytool run only when AC_SIGN_ID / AC_* notarization creds are set (release
# secrets); otherwise an unsigned .dmg is produced for local testing. Requires: pyinstaller.
set -euo pipefail
cd "$(dirname "$0")/.."

pyinstaller packaging/importdoctor.spec
APP="dist/ImportDoctor.app"

if [ -n "${AC_SIGN_ID:-}" ]; then
  codesign --deep --force --options runtime --sign "$AC_SIGN_ID" "$APP"
fi

hdiutil create -volname "Import Doctor" -srcfolder "$APP" -ov -format UDZO \
  dist/Import-Doctor-macos-universal.dmg

if [ -n "${AC_APPLE_ID:-}" ] && [ -n "${AC_TEAM_ID:-}" ] && [ -n "${AC_PASSWORD:-}" ]; then
  xcrun notarytool submit dist/Import-Doctor-macos-universal.dmg \
    --apple-id "$AC_APPLE_ID" --team-id "$AC_TEAM_ID" --password "$AC_PASSWORD" --wait
  xcrun stapler staple dist/Import-Doctor-macos-universal.dmg
fi
echo "Built dist/Import-Doctor-macos-universal.dmg"
