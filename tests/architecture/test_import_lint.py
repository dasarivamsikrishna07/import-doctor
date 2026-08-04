"""Enforces the hexagonal dependency rule: the domain core must import nothing heavy.

Two independent checks:
1. An import-smoke subprocess that imports every domain module and asserts no forbidden
   third-party module ended up in ``sys.modules`` (works without import-linter installed).
2. The import-linter contracts in ``.importlinter`` (skipped if the tool is unavailable).

See ``docs/06-development/02-coding-standards.md`` §6 and
``docs/02-architecture/02-domain-model.md`` §2.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SRC = REPO_ROOT / "src"

FORBIDDEN = (
    "PySide6",
    "PyQt5",
    "PyQt6",
    "pandas",
    "pyarrow",
    "openpyxl",
    "xlrd",
    "ijson",
    "lxml",
    "charset_normalizer",
)

_SMOKE = """
import importlib, pkgutil, sys
import importdoctor.domain as dom

# Import every submodule of the domain package.
for mod in pkgutil.walk_packages(dom.__path__, dom.__name__ + "."):
    importlib.import_module(mod.name)

forbidden = {!r}
leaked = sorted(m for m in forbidden if m in sys.modules)
print(",".join(leaked))
"""


def test_domain_import_is_pure() -> None:
    env = {"PYTHONPATH": str(SRC), "PATH": ""}
    result = subprocess.run(  # noqa: S603 - fixed args, no shell
        [sys.executable, "-c", _SMOKE.format(FORBIDDEN)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=str(REPO_ROOT),
        env={**env, "SYSTEMROOT": ""},
        check=False,
    )
    assert result.returncode == 0, result.stderr
    leaked = result.stdout.strip()
    assert leaked == "", f"domain imported forbidden heavy modules: {leaked}"


@pytest.mark.skipif(shutil.which("lint-imports") is None, reason="import-linter not installed")
def test_importlinter_contracts() -> None:
    result = subprocess.run(
        ["lint-imports"],  # noqa: S607 - resolved on PATH in dev/CI
        capture_output=True,
        text=True,
        # import-linter prints a UTF-8 box-drawing banner; without an explicit encoding
        # `text=True` decodes via the ANSI codepage on Windows (cp1252) and raises
        # UnicodeDecodeError inside subprocess's reader thread.
        encoding="utf-8",
        errors="replace",
        cwd=str(REPO_ROOT),
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
