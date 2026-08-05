"""Report the licence of every bundled runtime dependency.

Run after adding or upgrading a dependency and update THIRD-PARTY-NOTICES.txt from the output.
Reading the metadata beats maintaining the list by hand: a dependency that changes its licence
between versions is exactly the sort of thing nobody notices until a customer's lawyer asks.

Usage:  python tools/third_party_notices.py
"""

from __future__ import annotations

import tomllib
from importlib.metadata import PackageNotFoundError, metadata, version
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[1]

#: Pulled in indirectly but shipped in the bundle, so they belong in the notices too.
_TRANSITIVE = ("numpy", "et-xmlfile", "python-dateutil", "shiboken6", "PySide6-Essentials")


def declared_dependencies() -> list[str]:
    """Direct runtime dependencies, read from pyproject rather than duplicated here."""
    data = tomllib.loads((_REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    names = []
    for raw in data["project"]["dependencies"]:
        name = raw.split(">")[0].split("<")[0].split("=")[0].split("[")[0].strip()
        names.append(name)
    return names


def licence_of(name: str) -> str:
    """The licence identifier a package declares, however it chooses to declare it."""
    try:
        meta = metadata(name)
    except PackageNotFoundError:
        return "NOT INSTALLED"
    expression = (meta.get("License-Expression") or "").strip()
    if expression:
        return expression
    declared = (meta.get("License") or "").strip()
    if declared and "\n" not in declared:
        return declared
    classifiers = [
        line.split("::")[-1].strip()
        for line in (meta.get_all("Classifier") or [])
        if line.startswith("License")
    ]
    if classifiers:
        return " / ".join(classifiers)
    return declared.splitlines()[0] if declared else "UNDECLARED"


def main() -> None:
    names = declared_dependencies() + list(_TRANSITIVE)
    seen: set[str] = set()
    print(f"{'package':24} {'version':14} licence")
    print("-" * 78)
    flagged: list[str] = []
    for name in names:
        if name.lower() in seen:
            continue
        seen.add(name.lower())
        try:
            installed = version(name)
        except PackageNotFoundError:
            print(f"{name:24} {'--':14} NOT INSTALLED")
            continue
        licence = licence_of(name)
        print(f"{name:24} {installed:14} {licence}")
        if "GPL" in licence.upper():
            flagged.append(f"{name} ({licence})")

    if flagged:
        print()
        print("Copyleft components — these carry obligations for a proprietary product:")
        for entry in flagged:
            print(f"  * {entry}")
        print("See the Qt/PySide6 note at the top of THIRD-PARTY-NOTICES.txt.")


if __name__ == "__main__":
    main()
