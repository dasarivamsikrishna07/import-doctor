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
        "+1 (555) 123-4567",  # starts like a number, is not one; Excel would try to evaluate it
        "-1+1",
        "=cmd|' /C calc'!A0",
        "@SUM(A1:A9)",
        "-1,000.00",  # thousands separators are not accepted by the exemption
        "-",
    ],
)
def test_values_that_only_look_numeric_are_still_neutralized(value: str) -> None:
    text, sanitized = sanitize_formula(value, FormulaSafety.PREFIX_QUOTE)
    assert text == "'" + value
    assert sanitized is True
