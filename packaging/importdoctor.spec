# PyInstaller spec for Import Doctor (Module 36).
#
# Build:  pyinstaller packaging/importdoctor.spec
#
# Produces a one-folder bundle of the desktop app. Code-signing and OS installers are handled by
# the per-platform scripts in this directory; production signing certificates / notarization
# credentials are RELEASE SECRETS supplied at build time (delivery decision #6) — never in the repo.

# ruff: noqa
# type: ignore
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

block_cipher = None

# Package data (importdoctor/ui/themes/base.qss, py.typed): loaded via importlib.resources, so it
# must be bundled to resolve inside the frozen app.
datas = collect_data_files("importdoctor")
binaries = []

# hiddenimports:
#  - collect_submodules("importdoctor"): the rule registry loads built-in rules/fixers via
#    importlib.import_module (dynamic) and the UI is imported lazily, both invisible to static
#    analysis, so we pull in every app submodule.
#  - PySide6.Qt* + shiboken6: named explicitly so the official PySide6 hook activates despite Qt
#    being imported lazily inside run(); the hook then collects the Qt runtime + shiboken6.
# pyarrow / pandas / lxml / ijson / openpyxl / cryptography are handled entirely by their own
# PyInstaller hooks (bundled with pyinstaller-hooks-contrib) — no manual collection needed, which
# keeps the bundle lean and avoids dragging in their test suites.
hiddenimports = [
    *collect_submodules("importdoctor"),
    "PySide6.QtCore",
    "PySide6.QtGui",
    "PySide6.QtWidgets",
    "shiboken6",
]

# Legal texts must ship with the binary: several dependency licences require their text to
# accompany a distribution, and LGPL-3.0 (Qt/PySide6) requires the user be able to read it.
# The PySide6 wheels ship only a pointer to the commercial licence, so the LGPL and GPL texts
# are vendored in licenses/ and carried in here explicitly.
_LEGAL_FILES = [
    (str(Path(SPECPATH).parent / name), ".")
    for name in (
        "LICENSE.txt",
        "EULA.txt",
        "PRIVACY.md",
        "THIRD-PARTY-NOTICES.txt",
    )
] + [
    (str(Path(SPECPATH).parent / "licenses" / name), "licenses")
    for name in ("LGPL-3.0.txt", "GPL-3.0.txt")
]

a = Analysis(
    ["../src/importdoctor/__main__.py"],
    pathex=["../src"],
    binaries=binaries,
    datas=datas + _LEGAL_FILES,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "pytest"],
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
    upx=False,
    console=False,
    icon=str(Path(SPECPATH).parent / "src" / "importdoctor" / "ui" / "assets" / "app.ico"),
)
coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="ImportDoctor",
)
