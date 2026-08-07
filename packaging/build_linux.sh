#!/usr/bin/env bash
# Build a Linux AppImage for Import Doctor (Module 36).
# Signing (detached GPG) is applied only if GPG_KEY is set — otherwise an unsigned AppImage is
# produced for local testing. Requires: pyinstaller, appimagetool on PATH.
#
# NOTE: this script has never been executed. The Windows build script carried two faults that
# only appeared on running it, and the three fixed here were found the same way — by reading it
# against what the repository actually contains. Treat the first real run as a debugging session.
set -euo pipefail
cd "$(dirname "$0")/.."

pyinstaller --noconfirm packaging/importdoctor.spec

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

# appimagetool refuses an AppDir without an executable AppRun at its root; there was none, so
# packaging could never have succeeded. exec-ing through $APPDIR keeps the one-folder layout's
# relative paths intact.
cat > "$APPDIR/AppRun" <<'APPRUN'
#!/usr/bin/env bash
HERE="$(dirname "$(readlink -f "${0}")")"
exec "${HERE}/usr/bin/ImportDoctor" "$@"
APPRUN
chmod +x "$APPDIR/AppRun"

# The icon was copied from resources/icons/app.png, a path that does not exist in this repository,
# and the failure was swallowed by "|| true" — so the AppImage would have shipped with no icon and
# a .desktop entry pointing at nothing. tools/make_icon.py generates this PNG beside the .ico.
ICON="src/importdoctor/ui/assets/app-256.png"
if [ ! -f "$ICON" ]; then
  echo "error: $ICON is missing; run 'python tools/make_icon.py' first" >&2
  exit 1
fi
cp "$ICON" "$APPDIR/importdoctor.png"

if ! command -v appimagetool >/dev/null 2>&1; then
  echo "error: appimagetool not found on PATH; the bundle is at $APPDIR" >&2
  echo "get it from https://github.com/AppImage/AppImageKit/releases" >&2
  exit 1
fi

OUT="dist/Import_Doctor-x86_64.AppImage"
appimagetool "$APPDIR" "$OUT"
if [ ! -f "$OUT" ]; then
  echo "error: appimagetool reported success but $OUT is not there" >&2
  exit 1
fi

if [ -n "${GPG_KEY:-}" ]; then
  gpg --default-key "$GPG_KEY" --detach-sign "$OUT"
else
  echo "GPG_KEY not set; producing an unsigned AppImage"
fi

echo "Built $OUT ($(du -h "$OUT" | cut -f1))"
