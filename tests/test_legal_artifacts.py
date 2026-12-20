"""The legal artifacts a commercial release cannot ship without.

These are not style checks. Import Doctor is proprietary software built on Qt, which is used
under LGPL-3.0, and that licence imposes conditions that are easy to break by accident — by
switching the build to one-file mode, by tightening the EULA, or by dropping a licence text
from the bundle. Each test below pins one of those conditions.
"""

from __future__ import annotations

from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[1]

_REQUIRED = (
    "LICENSE.txt",
    "EULA.txt",
    "PRIVACY.md",
    "THIRD-PARTY-NOTICES.txt",
    "licenses/LGPL-3.0.txt",
    "licenses/GPL-3.0.txt",
)


@pytest.mark.parametrize("name", _REQUIRED)
def test_required_legal_document_exists(name: str) -> None:
    path = _ROOT / name
    assert path.is_file(), f"{name} is missing"
    assert path.stat().st_size > 200, f"{name} looks like a stub"


def test_owner_is_named_consistently() -> None:
    """A copyright notice naming nobody is worth nothing."""
    for name in ("LICENSE.txt", "EULA.txt", "PRIVACY.md", "THIRD-PARTY-NOTICES.txt"):
        text = (_ROOT / name).read_text(encoding="utf-8")
        assert "Vamsi Krishna Dasari" in text, f"{name} does not name the owner"


def test_the_lgpl_text_is_the_real_one() -> None:
    """Vendored from gnu.org rather than written from memory; a wrong text is worse than none."""
    text = (_ROOT / "licenses" / "LGPL-3.0.txt").read_text(encoding="utf-8")
    assert "GNU LESSER GENERAL PUBLIC LICENSE" in text
    assert "Version 3" in text


def test_the_eula_does_not_forbid_reverse_engineering_of_lgpl_parts() -> None:
    """An unqualified no-reverse-engineering clause would conflict with LGPL-3.0.

    The carve-out in section 9 is what keeps the Qt licence in compliance, so it is pinned
    here: tightening the EULA without noticing would put the product in breach.
    """
    eula = (_ROOT / "EULA.txt").read_text(encoding="utf-8")

    assert "reverse engineer" in eula.lower()
    assert "LGPL-3.0" in eula
    restriction = eula[eula.index("3. RESTRICTIONS") : eula.index("4. YOUR DATA")]
    assert "expressly permitted by the license of a third-party component" in restriction


def test_third_party_notices_names_every_runtime_dependency() -> None:
    """A dependency added without a notice entry is a licensing gap, not an oversight."""
    import tomllib

    pyproject = tomllib.loads((_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    declared = [
        raw.split(">")[0].split("<")[0].split("=")[0].split("[")[0].strip().lower()
        for raw in pyproject["project"]["dependencies"]
    ]
    notices = (_ROOT / "THIRD-PARTY-NOTICES.txt").read_text(encoding="utf-8").lower()

    missing = [name for name in declared if name not in notices]

    assert missing == [], f"not credited in THIRD-PARTY-NOTICES.txt: {missing}"


def test_the_bundle_stays_one_folder_so_qt_can_be_replaced() -> None:
    """LGPL-3.0 requires the user be able to substitute the Qt libraries.

    One-file mode fuses them into the executable and removes that ability, so the spec must
    keep exclude_binaries=True and a COLLECT step.
    """
    spec = (_ROOT / "packaging" / "importdoctor.spec").read_text(encoding="utf-8")

    assert "exclude_binaries=True" in spec
    assert "COLLECT(" in spec


def test_the_installer_shows_the_terms_before_installing() -> None:
    """The terms must be presented, and from the customer copy.

    dist/EULA.txt is written by build_windows.ps1 with the Owner's solicitor note removed; the
    working copy in the repository root keeps it.
    """
    iss = (_ROOT / "packaging" / "importdoctor.iss").read_text(encoding="utf-8")

    assert "LicenseFile=..\\dist\\EULA.txt" in iss


def test_legal_texts_ship_inside_the_built_bundle() -> None:
    spec = (_ROOT / "packaging" / "importdoctor.spec").read_text(encoding="utf-8")

    assert "_LEGAL_FILES" in spec
    assert "datas=datas + _LEGAL_FILES" in spec
    for name in ("LGPL-3.0.txt", "GPL-3.0.txt", "EULA.txt", "THIRD-PARTY-NOTICES.txt"):
        assert name in spec, f"{name} is not carried into the bundle"


def test_the_customer_licence_reads_as_finished() -> None:
    """Nothing in the agreement a customer accepts may look like an unfinished draft.

    The shipped copy previously carried a [CITY] placeholder and an instruction to the Owner,
    so the first thing a buyer read at the licence step was that the terms were provisional.
    """
    from pathlib import Path

    text = (Path(__file__).resolve().parents[1] / "EULA.txt").read_text(encoding="utf-8")
    agreement = text.split("NOTE FOR THE OWNER")[0]
    for draft_marker in ("[CITY]", "to be completed", "placeholder", "solicitor", "TODO"):
        assert (
            draft_marker.lower() not in agreement.lower()
        ), f"the customer-facing agreement contains {draft_marker!r}"
