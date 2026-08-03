"""Tests for the deterministic benchmark dataset generators."""

from __future__ import annotations

import json
from pathlib import Path

from benchmarks.datasets import generate_csv, generate_json, generate_xml


def test_csv_is_deterministic(tmp_path: Path) -> None:
    a = generate_csv(tmp_path / "a.csv", 200).read_bytes()
    b = generate_csv(tmp_path / "b.csv", 200).read_bytes()
    assert a == b


def test_csv_has_header_and_row_count(tmp_path: Path) -> None:
    text = generate_csv(tmp_path / "d.csv", 100).read_text(encoding="utf-8")
    lines = text.strip("\n").split("\n")
    assert lines[0] == "id,name,email,city,amount"
    assert len(lines) == 101  # header + 100 rows


def test_csv_injects_dirtiness(tmp_path: Path) -> None:
    text = generate_csv(tmp_path / "d.csv", 200).read_text(encoding="utf-8")
    assert ",," in text or ", ," in text or text.count(",\n") > 0  # empty required values exist
    assert '"' in text or " Reno " in text.replace('"', "")  # whitespace/quoting present


def test_json_is_valid_and_sized(tmp_path: Path) -> None:
    records = json.loads(generate_json(tmp_path / "d.json", 50).read_text(encoding="utf-8"))
    assert len(records) == 50
    assert set(records[0]) == {"id", "name", "email", "city", "amount"}


def test_xml_is_wellformed_and_sized(tmp_path: Path) -> None:
    import xml.etree.ElementTree as ET

    path = generate_xml(tmp_path / "d.xml", 30)
    tree = ET.parse(path)
    rows = tree.getroot().findall("row")
    assert len(rows) == 30


def test_seed_changes_output(tmp_path: Path) -> None:
    a = generate_csv(tmp_path / "a.csv", 100, seed=1).read_bytes()
    b = generate_csv(tmp_path / "b.csv", 100, seed=2).read_bytes()
    assert a != b
