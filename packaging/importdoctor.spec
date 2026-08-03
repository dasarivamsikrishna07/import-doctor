# PyInstaller spec for Import Doctor (Module 36).
#
# Build:  pyinstaller packaging/importdoctor.spec
#
# Produces a one-folder bundle of the desktop app. Code-signing and OS installers are handled by
# the per-platform scripts in this directory; production signing certificates / notarization
# credentials are RELEASE SECRETS supplied at build time (delivery decision #6) — never in the repo.

# ruff: noqa
# type: ignore
from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules

block_cipher = None

# Package data (importdoctor/ui/themes/base.qss, py.typed): loaded via importlib.resources, so it
# must be bundled to resolve inside the frozen app.
datas = collect_data_files("importdoctor")
binaries = []

# The rule registry loads built-in rules/fixers via importlib.import_module (dynamic), and the UI
# is imported lazily — PyInstaller's static analysis misses both. Collect ALL importdoctor
# submodules so nothing is left out of the bundle.
appmods = collect_submodules("importdoctor")

# PySide6/pandas/lxml/openpyxl have PyInstaller hooks that collect their Qt runtime / C libs
# selectively. We only name the modules explicitly so the hooks activate — the app imports Qt
# LAZILY (inside run()), which PyInstaller's static analysis would otherwise miss. Naming
# PySide6.QtWidgets pulls in the Qt runtime + shiboken6 via the hook.
hiddenimports = [
    *appmods,
    "PySide6.QtCore",
    "PySide6.QtGui",
    "PySide6.QtWidgets",
    "shiboken6",
    "lxml.etree",
    "lxml._elementpath",
    "openpyxl",
    "charset_normalizer",
    "cryptography",
]

# pyarrow / ijson need their compiled extensions (pyarrow.lib, the ijson yajl2 C backend); their
# hooks are unreliable, so collect_all grabs the .so/.lib + submodules. These are the only heavy
# collect_all calls — collecting all of PySide6/pandas is what made the earlier build crawl.
for _pkg in ("pyarrow", "ijson"):
    _d, _b, _h = collect_all(_pkg)
    datas += _d
    binaries += _b
    hiddenimports += _h

a = Analysis(
    ["../src/importdoctor/__main__.py"],
    pathex=["../src"],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    # Trim weight: GUI toolkits we don't use, and the test suites collect_all pulled in.
    excludes=["tkinter", "matplotlib", "pytest", "pyarrow.tests", "pandas.tests"],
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
