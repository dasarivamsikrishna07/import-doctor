"""The support address is defined once and used everywhere.

Changing ``constants.SUPPORT_EMAIL`` to a company address later must be a one-line edit. These
tests fail if a literal address is hard-coded somewhere in the code, or if a customer-facing
document drifts out of step with the constant.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from importdoctor.constants import SUPPORT_EMAIL

REPO = Path(__file__).resolve().parents[1]
SRC = REPO / "src"

#: Anything that looks like an email address.
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")

#: Domains reserved for illustration. Sample addresses in a rule's explanation or a worked
#: example in the manual are not contact details and must not be flagged as ones.
_EXAMPLE_DOMAINS = ("example.com", "example.org", "acme.com", "acme.example", "globex", "initech")


def _is_example(address: str) -> bool:
    lowered = address.lower()
    return any(domain in lowered for domain in _EXAMPLE_DOMAINS)


#: Customer-facing documents. Being text, they cannot import the constant, so they are checked
#: against it instead — a mismatch fails the build rather than shipping a stale address.
CUSTOMER_FACING = [
    "README.md",
    "EULA.txt",
    "PRIVACY.md",
    "LICENSE.txt",
    "docs/USER-GUIDE.md",
    "packaging/importdoctor.iss",
]


def test_the_support_address_is_a_real_one_we_control() -> None:
    """No placeholder or invented domain may ship as the support contact."""
    assert SUPPORT_EMAIL == "dasarivamsikrishna07@gmail.com"
    assert "example.com" not in SUPPORT_EMAIL
    assert "importdoctor.com" not in SUPPORT_EMAIL


def test_no_source_file_hard_codes_an_email_address() -> None:
    """Every support reference in code must read the constant.

    constants.py itself is the one place the literal is allowed to appear.
    """
    offenders: list[str] = []
    for path in sorted(SRC.rglob("*.py")):
        if path.name == "constants.py":
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            for match in _EMAIL.finditer(line):
                if not _is_example(match.group(0)):
                    offenders.append(f"{path.relative_to(REPO)}:{number}: {match.group(0)}")
    assert offenders == [], (
        "hard-coded email address; use constants.SUPPORT_EMAIL instead:\n" + "\n".join(offenders)
    )


@pytest.mark.parametrize("relative", CUSTOMER_FACING)
def test_customer_facing_documents_carry_the_current_address(relative: str) -> None:
    text = (REPO / relative).read_text(encoding="utf-8", errors="replace")
    assert SUPPORT_EMAIL in text, f"{relative} does not name the support address"


@pytest.mark.parametrize("relative", CUSTOMER_FACING)
def test_customer_facing_documents_name_no_other_address(relative: str) -> None:
    """A second address is a second place to keep up to date, and confuses the customer."""
    text = (REPO / relative).read_text(encoding="utf-8", errors="replace")
    found = {match.group(0) for match in _EMAIL.finditer(text) if not _is_example(match.group(0))}
    assert found <= {SUPPORT_EMAIL}, f"{relative} names other addresses: {sorted(found)}"


def test_no_invented_domain_is_referenced_anywhere_customer_facing() -> None:
    """We do not own importdoctor.com or importdoctor.app; nothing may imply we do."""
    invented = ("importdoctor.com", "importdoctor.app", "support@importdoctor")
    offenders: list[str] = []
    for relative in CUSTOMER_FACING:
        text = (REPO / relative).read_text(encoding="utf-8", errors="replace").lower()
        offenders += [f"{relative}: {name}" for name in invented if name in text]
    assert offenders == [], "invented domain in customer-facing text: " + ", ".join(offenders)


def test_the_response_time_is_stated_where_a_customer_will_look() -> None:
    """Setting the expectation is part of the support promise."""
    for relative in ("README.md", "docs/USER-GUIDE.md"):
        text = (REPO / relative).read_text(encoding="utf-8", errors="replace").lower()
        assert "business days" in text, f"{relative} does not state a response time"
