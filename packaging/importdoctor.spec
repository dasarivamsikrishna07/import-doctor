# PyInstaller spec for Import Doctor (Module 36).
#
# Build:  pyinstaller packaging/importdoctor.spec
#
# Produces a one-folder bundle of the desktop app. Code-signing and OS installers are handled by
# the per-platform scripts in this directory; production signing certificates / notarization
# credentials are RELEASE SECRETS supplied at build time (delivery decision #6) — never in the repo.

# ruff: noqa
# type: ignore
block_cipher = None


a = Analysis(
    ["../src/importdoctor/__main__.py"],
    pathex=["../src"],
    binaries=[],
    datas=[("../resources", "resources")],
    hiddenimports=["importdoctor"],
    hookspath=[],
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib"],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="ImportDoctor",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    icon="../resources/icons/app.ico",
)
coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="ImportDoctor",
)
