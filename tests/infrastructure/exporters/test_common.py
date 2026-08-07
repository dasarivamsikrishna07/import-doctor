"""Tests for shared exporter helpers (atomic write, column resolution, formula safety)."""

from __future__ import annotations

from pathlib import Path

import pytest

from importdoctor.domain.errors import ExportError
from importdoctor.domain.models.export import ExportOptions, FormulaSafety
from importdoctor.infrastructure.exporters._common import (
    AtomicWriter,
    resolve_columns,
    sanitize_formula,
)
from tests.fakes.fake_dataset import FakeDataset


def _options(**kw: object) -> ExportOptions:
    base: dict[str, object] = {"format_id": "csv"}
    base.update(kw)
    return ExportOptions(**base)  # type: ignore[arg-type]


def test_atomic_writer_commits_on_success(tmp_path: Path) -> None:
    target = tmp_path / "out.bin"
    with AtomicWriter(str(target), overwrite=False) as fh:
        fh.write(b"hello")
    assert target.read_bytes() == b"hello"
    assert not list(tmp_path.glob(".importdoctor-*.tmp"))


def test_atomic_writer_refuses_existing_without_overwrite(tmp_path: Path) -> None:
    target = tmp_path / "out.bin"
    target.write_bytes(b"old")
    with pytest.raises(ExportError, match="already exists"):
        with AtomicWriter(str(target), overwrite=False) as fh:
            fh.write(b"new")
    assert target.read_bytes() == b"old"


def test_atomic_writer_cleans_up_on_error(tmp_path: Path) -> None:
    target = tmp_path / "out.bin"
    with pytest.raises(RuntimeError):
        with AtomicWriter(str(target), overwrite=False) as fh:
            fh.write(b"partial")
            raise RuntimeError("boom")
    assert not target.exists()
    assert not list(tmp_path.glob(".importdoctor-*.tmp"))


def test_resolve_columns_default_all() -> None:
    ds = FakeDataset(["a", "b"], [[1, 2]])
    assert resolve_columns(ds, _options()) == ("a", "b")


def test_resolve_columns_include_subset() -> None:
    ds = FakeDataset(["a", "b", "c"], [[1, 2, 3]])
    assert resolve_columns(ds, _options(include_columns=("a", "c"))) == ("a", "c")


def test_resolve_columns_reorder() -> None:
    ds = FakeDataset(["a", "b", "c"], [[1, 2, 3]])
    assert resolve_columns(ds, _options(column_order=("c", "a"))) == ("c", "a", "b")


def test_resolve_columns_unknown_raises() -> None:
    ds = FakeDataset(["a"], [[1]])
    with pytest.raises(ExportError, match="Unknown export column"):
        resolve_columns(ds, _options(include_columns=("nope",)))


@pytest.mark.parametrize("prefix", ["=", "+", "-", "@", "\t", "\r"])
def test_sanitize_prefix_quote(prefix: str) -> None:
    text, was = sanitize_formula(f"{prefix}cmd", FormulaSafety.PREFIX_QUOTE)
    assert was is True
    assert text == f"'{prefix}cmd"


def test_sanitize_prefix_tab() -> None:
    text, was = sanitize_formula("=x", FormulaSafety.PREFIX_TAB)
    assert was is True
    assert text == "\t=x"


def test_sanitize_none_mode_and_safe_values() -> None:
    assert sanitize_formula("=x", FormulaSafety.NONE) == ("=x", False)
    assert sanitize_formula("safe", FormulaSafety.PREFIX_QUOTE) == ("safe", False)
    assert sanitize_formula("", FormulaSafety.PREFIX_QUOTE) == ("", False)


@pytest.mark.parametrize("value", ["-150.00", "+42", "-0.5", "-1", "+0.25"])
def test_plain_numbers_are_never_quoted(value: str) -> None:
    """An accounting export came back with '-150.00, which no importer reads as -150.

    A number is read as a number, never run as a formula, so quoting it protects nobody.
    """
    text, sanitized = sanitize_formula(value, FormulaSafety.PREFIX_QUOTE)
    assert text == value
    assert sanitized is False


@pytest.mark.parametrize(
    "value",
    [
        "-1+1",  # arithmetic: a spreadsheet really would evaluate this
        "=cmd|' /C calc'!A0",
        "@SUM(A1:A9)",
        # NB "-1,000.00" is deliberately NOT here. It has no letter, no "!" and no "|", so no
        # formula can execute; quoting it only corrupted accounting exports.
    ],
)
def test_values_that_only_look_numeric_are_still_neutralized(value: str) -> None:
    text, sanitized = sanitize_formula(value, FormulaSafety.PREFIX_QUOTE)
    assert text == "'" + value
    assert sanitized is True


@pytest.mark.parametrize(
    "value",
    [
        "+44 20 7946 0958",  # UK
        "+1 (555) 123-4567",  # US with brackets
        "+971 4 123 4567",  # UAE
        "+81 3 1234 5678",  # Japan
        "-1234",
        "+44-20-7946-0958",
    ],
)
def test_phone_numbers_are_not_quoted(value: str) -> None:
    """A CRM export round-tripped through the product returned every phone with an apostrophe.

    A sign followed only by digits, spaces and brackets names no function, references no cell and
    opens no DDE channel, so there is no formula for a spreadsheet to run.
    """
    text, sanitized = sanitize_formula(value, FormulaSafety.PREFIX_QUOTE)
    assert text == value
    assert sanitized is False


@pytest.mark.parametrize(
    "payload",
    [
        "=cmd|' /C calc'!A0",
        "+cmd|' /C calc'!A0",
        "-2+3+cmd|' /C calc'!A0",
        "@SUM(1+9)*cmd|' /C calc'!A0",
        '=HYPERLINK("http://evil","click")',
        "+SUM(A1:A9)",
        "-A1",
        "=1+1",
        "@A1",
    ],
)
def test_every_known_injection_payload_is_still_neutralized(payload: str) -> None:
    """The exemptions must not open a hole. Each of these needs a letter, a '!' or a '|'."""
    text, sanitized = sanitize_formula(payload, FormulaSafety.PREFIX_QUOTE)
    assert text == "'" + payload
    assert sanitized is True


@pytest.mark.parametrize(
    "value",
    [
        "-7.56480581685e-05",  # scientific notation in a research dataset
        "-2.44929359829e-15",
        "+1.5E+10",
        "-93,4724",  # European decimal in a sales export
        "-1.234,56",
    ],
)
def test_scientific_and_european_numbers_are_not_quoted(value: str) -> None:
    """These came back from a real export with a leading apostrophe attached."""
    text, sanitized = sanitize_formula(value, FormulaSafety.PREFIX_QUOTE)
    assert text == value
    assert sanitized is False


@pytest.mark.parametrize("payload", ["-e1|cmd", "+e", "-1e", "=1e5", "@1e5"])
def test_exponent_lookalikes_are_still_neutralized(payload: str) -> None:
    """ "e" is admitted only as an exponent marker before digits, never to start a name."""
    text, sanitized = sanitize_formula(payload, FormulaSafety.PREFIX_QUOTE)
    assert sanitized is True, f"{payload!r} should not be exempt"
    assert text == "'" + payload
