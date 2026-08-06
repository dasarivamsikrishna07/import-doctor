"""Consistency checks over the Inno Setup script.

The installer is assembled from two sections that have to agree: ``[Files]`` decides what lands
where, ``[Icons]`` points shortcuts at the result. Nothing but a real build reveals a mismatch,
and a build takes minutes — so the agreement is asserted here instead.
"""

from __future__ import annotations

import re
from pathlib import Path

ISS = Path(__file__).resolve().parents[2] / "packaging" / "importdoctor.iss"

# DestDir with the closing quote straight after the brace means the install root itself; a
# subdirectory would read DestDir: "{app}\something".
_ROOT_FILE = re.compile(r'Source:\s*"([^"]+)";\s*DestDir:\s*"\{app\}"')
_BUNDLE_COPY = re.compile(r'Source:\s*"[^"]*dist.ImportDoctor.\*"')
_APP_SHORTCUT = re.compile(r'Filename:\s*"\{app\}.([^"\\]+)"')


def _script() -> str:
    return ISS.read_text(encoding="utf-8")


def test_shortcuts_point_at_files_the_installer_actually_places() -> None:
    """A shortcut to a file nothing installs is a dead entry in the customer's Start Menu.

    PyInstaller 6 places bundled data under _internal, so shortcuts to the EULA and the
    third-party notices resolved to nothing in the shipped installer. The defect is invisible
    in the source and reachable only by building and looking.
    """
    script = _script()
    placed = {Path(m.group(1)).name.lower() for m in _ROOT_FILE.finditer(script)}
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
    placed = {Path(m.group(1)).name for m in _ROOT_FILE.finditer(_script())}
    for name in ("EULA.txt", "LICENSE.txt", "THIRD-PARTY-NOTICES.txt"):
        assert name in placed, f"{name} is not installed to the application root"


def test_referenced_source_files_exist() -> None:
    """Every explicit Source is resolved relative to packaging/; a typo fails the build late."""
    for match in _ROOT_FILE.finditer(_script()):
        source = match.group(1)
        if "dist" in source:  # produced by PyInstaller, absent until a build has run
            continue
        assert (ISS.parent / source).resolve().exists(), f"{source} does not exist"
