"""Tests for SDK versioning + compatibility."""

from __future__ import annotations

import pytest

from importdoctor.sdk.version import API_VERSION, SDK_VERSION, Version, compatible, parse


def test_api_version_is_major_minor_of_sdk() -> None:
    sdk = parse(SDK_VERSION)
    assert API_VERSION == f"{sdk.major}.{sdk.minor}"


def test_parse_full_and_short() -> None:
    assert parse("1.2.3") == Version(1, 2, 3)
    assert parse("1.2") == Version(1, 2, 0)
    assert str(parse("1.2.3")) == "1.2.3"
    assert parse("2.5").api == "2.5"


@pytest.mark.parametrize("bad", ["", "1", "x.y", "1.2.3.4", "1.2-rc1"])
def test_parse_rejects_invalid(bad: str) -> None:
    with pytest.raises(ValueError, match="invalid version"):
        parse(bad)


@pytest.mark.parametrize(
    ("plugin", "host", "ok"),
    [
        ("1.2", "1.2", True),
        ("1.2", "1.3", True),  # host newer minor
        ("1.2", "1.1", False),  # host too old
        ("1.2", "2.0", False),  # breaking major
        ("2.0", "1.9", False),
        ("bad", "1.2", False),  # invalid -> incompatible, not raising
    ],
)
def test_compatible(plugin: str, host: str, ok: bool) -> None:
    assert compatible(plugin, host) is ok


def test_compatible_defaults_to_host_api_version() -> None:
    assert compatible(API_VERSION) is True
