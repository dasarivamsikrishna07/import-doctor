"""Tests for the concrete supporting contracts in :mod:`importdoctor.domain.ports`
and structural conformance of fakes to the runtime-checkable protocols.

Importing the module also executes (and thus covers) every Protocol/dataclass/enum
definition; the elided ``...`` method bodies are excluded from coverage by config.
"""

from __future__ import annotations

from importdoctor.domain import ports
from importdoctor.domain.models.dataset import Dataset
from tests.fakes.fake_dataset import FakeDataset


def test_export_options_defaults() -> None:
    from importdoctor.domain.models.export import JsonShape

    opts = ports.ExportOptions(format_id="csv")
    assert opts.encoding == "utf-8"
    assert opts.json_shape is JsonShape.RECORDS
    assert opts.emit_change_log is False
    assert opts.delimiter == ","


def test_plugin_info_fields() -> None:
    info = ports.PluginInfo(
        plugin_id="acme.iban",
        name="IBAN rules",
        version="1.0.0",
        api_version="1.0",
        entry_points=("importdoctor.rules",),
        permissions=(),
    )
    assert info.enabled is True
    assert info.error is None


def test_rule_scope_members() -> None:
    assert {s.value for s in ports.RuleScope} == {
        "cell",
        "column",
        "row",
        "cross_row",
        "dataset",
    }


def test_all_ports_are_exposed() -> None:
    for name in (
        "Parser",
        "Rule",
        "Fixer",
        "Exporter",
        "SchemaValidator",
        "RuleRegistry",
        "ConfigStore",
        "SessionStore",
        "Logger",
        "CancellationToken",
        "DatasetSink",
        "DatasetFactory",
    ):
        assert hasattr(ports, name), name


def test_runtime_checkable_protocol_conformance() -> None:
    # FakeDataset structurally satisfies the Dataset protocol.
    assert isinstance(FakeDataset(["a"], [[1]]), Dataset)
