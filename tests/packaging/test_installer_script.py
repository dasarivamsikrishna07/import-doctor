"""Consistency checks over the Inno Setup script.

The installer is assembled from two sections that have to agree: ``[Files]`` decides what lands
where, ``[Icons]`` points shortcuts at the result. Nothing but a real build reveals a mismatch,
and a build takes minutes — so the agreement is asserted here instead.
"""

from __future__ import annotations

import re
from pathlib import Path, PureWindowsPath

ISS = Path(__file__).resolve().parents[2] / "packaging" / "importdoctor.iss"

# DestDir with the closing quote straight after the brace means the install root itself; a
# subdirectory would read DestDir: "{app}\something".
_ROOT_FILE = re.compile(r'Source:\s*"([^"]+)";\s*DestDir:\s*"\{app\}"')
_BUNDLE_COPY = re.compile(r'Source:\s*"[^"]*dist.ImportDoctor.\*"')
_APP_SHORTCUT = re.compile(r'Filename:\s*"\{app\}.([^"\\]+)"')


def _script() -> str:
    return ISS.read_text(encoding="utf-8")


def _iss_path(source: str) -> PureWindowsPath:
    """An Inno Setup path is a Windows path: on Linux and macOS ``Path`` would not split it at
    the backslashes, so ``..\\dist\\EULA.txt`` would read as one long file name."""
    return PureWindowsPath(source)


def test_shortcuts_point_at_files_the_installer_actually_places() -> None:
    """A shortcut to a file nothing installs is a dead entry in the customer's Start Menu.

    PyInstaller 6 places bundled data under _internal, so shortcuts to the EULA and the
    third-party notices resolved to nothing in the shipped installer. The defect is invisible
    in the source and reachable only by building and looking.
    """
    script = _script()
    placed = {_iss_path(m.group(1)).name.lower() for m in _ROOT_FILE.finditer(script)}
    referenced = {
        name
        for name in (m.group(1).lower() for m in _APP_SHORTCUT.finditer(script))
        # "{#AppExeName}" and friends are preprocessor variables resolved at compile time, and
        # the executable they name comes from the bundle copy rather than its own [Files] entry.
        if not name.startswith("{#")
    }

    assert _BUNDLE_COPY.search(script), "the PyInstaller bundle is no longer copied into {app}"
    missing = sorted(name for name in referenced if name not in placed)
    assert missing == [], f"shortcuts point at files nothing installs: {', '.join(missing)}"


def test_the_terms_are_installed_where_a_customer_can_find_them() -> None:
    """A proprietary product must put its licence somewhere other than a bundle internals dir."""
    placed = {_iss_path(m.group(1)).name for m in _ROOT_FILE.finditer(_script())}
    for name in ("EULA.txt", "LICENSE.txt", "THIRD-PARTY-NOTICES.txt"):
        assert name in placed, f"{name} is not installed to the application root"


def test_referenced_source_files_exist() -> None:
    """Every explicit Source is resolved relative to packaging/; a typo fails the build late."""
    for match in _ROOT_FILE.finditer(_script()):
        source = match.group(1)
        if "dist" in source:  # produced by PyInstaller, absent until a build has run
            continue
        resolved = ISS.parent.joinpath(*_iss_path(source).parts).resolve()
        assert resolved.exists(), f"{source} does not exist"


def test_the_installer_ships_the_stripped_licence_not_the_working_copy() -> None:
    """The repo EULA carries a solicitor note that must never reach a customer.

    It was previously shown at the licence-acceptance step and installed to disk, so the first
    thing a buyer read was that the agreement they were accepting is an unreviewed draft.
    build_windows.ps1 writes a stripped copy to dist/ and the installer takes it from there.
    """
    script = _script()
    assert r"LicenseFile=..\dist\EULA.txt" in script, "licence prompt must use the stripped copy"
    assert r'Source: "..\dist\EULA.txt"' in script, "installed copy must be the stripped one"
    assert r'Source: "..\EULA.txt"' not in script, "the working copy must not be shipped"


def test_the_build_strips_the_owner_note_and_verifies_it() -> None:
    build = (ISS.parent / "build_windows.ps1").read_text(encoding="utf-8")
    assert "NOTE FOR THE OWNER" in build, "the build must know which block to remove"
    assert "throw" in build, "the build must fail if the note survives into the shipped copy"
