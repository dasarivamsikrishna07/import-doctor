#!/usr/bin/env bash
# Build a Linux AppImage for Import Doctor (Module 36).
# Signing (detached GPG) is applied only if GPG_KEY is set — otherwise an unsigned AppImage is
# produced for local testing. Requires: pyinstaller, appimagetool on PATH.
set -euo pipefail
cd "$(dirname "$0")/.."

pyinstaller packaging/importdoctor.spec
APPDIR="dist/ImportDoctor.AppDir"
rm -rf "$APPDIR"
mkdir -p "$APPDIR/usr/bin"
cp -r dist/ImportDoctor/* "$APPDIR/usr/bin/"

cat > "$APPDIR/importdoctor.desktop" <<'DESKTOP'
[Desktop Entry]
Name=Import Doctor
Exec=ImportDoctor
Icon=importdoctor
Type=Application
Categories=Utility;
DESKTOP
cp resources/icons/app.png "$APPDIR/importdoctor.png" 2>/dev/null || true

if command -v appimagetool >/dev/null 2>&1; then
  appimagetool "$APPDIR" dist/Import_Doctor-x86_64.AppImage
  if [ -n "${GPG_KEY:-}" ]; then
    gpg --default-key "$GPG_KEY" --detach-sign dist/Import_Doctor-x86_64.AppImage
  fi
  echo "Built dist/Import_Doctor-x86_64.AppImage"
else
  echo "appimagetool not found; bundle is at $APPDIR (skipping AppImage packaging)"
fi
