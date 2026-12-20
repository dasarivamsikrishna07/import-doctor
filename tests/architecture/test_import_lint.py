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


def _lint_imports_executable() -> str | None:
    """Locate ``lint-imports``, looking beside this interpreter before falling back to PATH.

    Running the suite as ``.venv/bin/python -m pytest`` does not put the venv's script directory
    on PATH, so a plain ``shutil.which`` found nothing and this contract check quietly skipped --
    an architecture gate that reported as passing while never having run.
    """
    scripts = Path(sys.executable).parent
    for name in ("lint-imports", "lint-imports.exe"):
        candidate = scripts / name
        if candidate.exists():
            return str(candidate)
    return shutil.which("lint-imports")


LINT_IMPORTS = _lint_imports_executable()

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


@pytest.mark.skipif(LINT_IMPORTS is None, reason="import-linter not installed")
def test_importlinter_contracts() -> None:
    assert LINT_IMPORTS is not None  # guaranteed by the skipif; narrows the type for mypy
    # S603: the path is resolved from this interpreter's own script directory, not user input.
    result = subprocess.run(  # noqa: S603
        [LINT_IMPORTS],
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
